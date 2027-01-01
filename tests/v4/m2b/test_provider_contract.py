from __future__ import annotations

import ast
import importlib
import inspect
import json
from pathlib import Path
from types import ModuleType

import pytest

from ntv4.marketdata import binance_public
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
from ntv4.validation.outcomes import OutcomeCode
from ntv4.validation.window import (
    RESOLVED_WINDOW_SCHEMA_VERSION,
    ResolvedWindow,
    WindowMode,
)


ROOT = Path(__file__).resolve().parents[3]
DURATION_NS = 900_000_000_000


def _module(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:
        pytest.fail(f"Task 5 module is not implemented: {exc}")


def _requirements() -> DataRequirements:
    selector = InstrumentSelector.create(
        instrument_key="sol_eur",
        roles=(InstrumentRole.TRADABLE,),
        selector_schema_version="fixture-selector/v2",
        selector_payload={"instrument_code": "SOL-EUR"},
    )
    stream = StreamRequirement(
        stream_id="sol_eur_15m",
        instrument_key="sol_eur",
        data_kind=StreamKind.BAR,
        duration_ns=str(DURATION_NS),
        price_type="last",
        aggregation_type="external",
        required_provider_capability_id="fixture-candles/v2",
    )
    return DataRequirements(
        schema_version=DATA_REQUIREMENTS_SCHEMA_VERSION,
        strategy_adapter_id="portable_strategy/v1",
        source_binding_id="fixture-binding:v1",
        provider_adapter_id="fixture_public/v2",
        provider_capability_id="fixture-candles/v2",
        venue="XEUR",
        market_type=MarketType.SPOT,
        instrument_selectors=(selector,),
        streams=(stream,),
        warmup=(DataStreamWarmup(stream.stream_id, 1, str(DURATION_NS)),),
        cutoff_alignment_ns=str(DURATION_NS),
        required_metadata_field_ids=("price_precision",),
        strategy_extension=StrategyExtensionPayload.create(
            schema_version="portable-private/v1",
            payload={"opaque": "not-provider-data"},
        ),
    )


def _window() -> ResolvedWindow:
    return ResolvedWindow(
        schema_version=RESOLVED_WINDOW_SCHEMA_VERSION,
        mode=WindowMode.EXPLICIT,
        start_utc="2026-01-01T00:00:00Z",
        end_exclusive_utc="2026-01-01T00:15:00Z",
        start_ns="1767225600000000000",
        end_exclusive_ns="1767226500000000000",
        resolution_time_utc="2026-01-02T00:00:00Z",
        resolution_time_ns="1767312000000000000",
        settle_buffer_seconds=0,
        settled_through_ns="1767312000000000000",
        cutoff_alignment_ns=str(DURATION_NS),
        lookback=None,
    )


def test_fixture_provider_carries_non_usdt_and_15m_through_generic_coordinator(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    fixture = _module("ntv4.validation.providers.fixture_public")
    provider = fixture.FixturePublicAdapter(
        rows=(
            {
                "instrument_code": "SOL-EUR",
                "source_open_ns": "1767225600000000000",
                "source_close_inclusive_ns": "1767226499999000000",
                "source_unit_ns": "1000000",
                "open": "100.00",
                "high": "102.00",
                "low": "99.50",
                "close": "101.25",
                "volume": "3.50",
            },
        )
    )
    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="fixture_public/v2",
                source_lock=SourceLock("fixture_public.py", "f" * 64),
                factory=lambda: provider,
            ),
        )
    )

    policy = acquisition.AcquisitionStoragePolicy(
        generation_root=tmp_path,
        acquisition_policy_ref="fixture_archive_rest/v1",
        minimum_free_after_bytes=25_000_000_000,
    )
    with acquisition.StagingArtifactStore(tmp_path) as store:
        result = acquisition.coordinate_acquisition(
            _requirements(),
            _window(),
            policy,
            "fixture_public/v2",
            registry,
            artifact_store=store,
        )

    assert result.outcome.value == 0
    assert result.provider_plan.items[0].provider_instrument_code == "SOL-EUR"
    assert result.provider_plan.items[0].duration_ns == str(DURATION_NS)
    assert result.candidates[0].instrument_id == "SOL-EUR.XEUR"
    assert result.candidates[0].bar_interval_ns == str(DURATION_NS)


def test_fixture_adapter_rejects_any_nonreviewed_acquisition_policy(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    fixture = _module("ntv4.validation.providers.fixture_public")
    provider = fixture.FixturePublicAdapter(rows=())
    registry = ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id=fixture.FIXTURE_ADAPTER_ID,
                source_lock=SourceLock("fixture_public.py", "f" * 64),
                factory=lambda: provider,
            ),
        )
    )

    policy = acquisition.AcquisitionStoragePolicy(
        generation_root=tmp_path,
        acquisition_policy_ref="other-reviewed-policy/v1",
        minimum_free_after_bytes=25_000_000_000,
    )
    with acquisition.StagingArtifactStore(tmp_path) as store:
        with pytest.raises(ValueError, match="policy|supported|reviewed"):
            acquisition.coordinate_acquisition(
                _requirements(),
                _window(),
                policy,
                fixture.FIXTURE_ADAPTER_ID,
                registry,
                artifact_store=store,
            )


def test_fixture_plan_dataclasses_reject_forged_external_values() -> None:
    fixture = _module("ntv4.validation.providers.fixture_public")
    with pytest.raises(ValueError, match="stream|instrument|plan"):
        fixture.FixturePlanItem(
            stream_id="",
            provider_instrument_code="SOL-EUR",
            instrument_id="SOL-EUR.XEUR",
            duration_ns=str(DURATION_NS),
            venue="XEUR",
            market_type="spot",
        )

    valid_item = fixture.FixturePlanItem(
        stream_id="sol_eur_15m",
        provider_instrument_code="SOL-EUR",
        instrument_id="SOL-EUR.XEUR",
        duration_ns=str(DURATION_NS),
        venue="XEUR",
        market_type="spot",
    )
    with pytest.raises(ValueError, match="requirements|hash|plan"):
        fixture.FixturePlan(
            data_requirements_id="not-a-hash",
            items=(valid_item,),
            acquisition_policy_ref=fixture.FIXTURE_ACQUISITION_POLICY_REF,
        )


def test_generic_modules_have_no_provider_or_strategy_token_assumptions() -> None:
    forbidden_literals = {
        "USDT",
        "BTC",
        "BINANCE",
        "5m",
        "1h",
        "/api/v3/klines",
        ".CHECKSUM",
        "strategy_extension",
    }
    for relative in (
        "ntv4/validation/acquisition.py",
        "ntv4/validation/normalization.py",
        "ntv4/validation/dataset.py",
        "ntv4/validation/publication.py",
    ):
        source = (ROOT / relative).read_text(encoding="utf-8")
        tree = ast.parse(source)
        string_literals = {
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        for forbidden in forbidden_literals:
            assert all(forbidden not in literal for literal in string_literals), (
                relative,
                forbidden,
            )


def test_provider_plan_surface_cannot_receive_strategy_extension() -> None:
    acquisition = _module("ntv4.validation.acquisition")
    fields = tuple(inspect.signature(acquisition.ProviderPlanningRequest).parameters)
    assert "strategy_extension" not in fields
    assert "strategy_yaml" not in fields
    assert "provider_symbol" not in fields
    assert "provider_interval" not in fields
    assert "endpoint" not in fields


def test_binance_adapter_resolves_selector_only_through_bound_exchange_info(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    provider = _module("ntv4.validation.providers.binance_spot_public")
    exchange_info = (
        Path(__file__).with_name("fixtures") / "binance/exchange-info.json"
    ).read_bytes()
    adapter = provider.BinanceSpotPublicAdapter(
        exchange_info_response=provider.RawHttpResponse(
            final_url=provider.BINANCE_SPOT_INFO,
            status=200,
            headers={"Content-Type": "application/json"},
            body=exchange_info,
        ),
        archive_request=lambda _url: (_ for _ in ()).throw(
            AssertionError("planning must not retrieve archives")
        ),
        rest_request=lambda _url, _params: (_ for _ in ()).throw(
            AssertionError("planning must not retrieve REST pages")
        ),
        sleep=lambda _seconds: None,
    )
    selector = acquisition.ProviderSelectorView(
        instrument_key="reference",
        roles=("reference",),
        selector_schema_version=provider.BINANCE_SELECTOR_SCHEMA,
        selector_payload_sha256="a" * 64,
        selector_payload={"base_asset": "BTC", "quote_asset": "USDT"},
    )
    stream = acquisition.ProviderStreamView(
        stream_id="reference-bars",
        instrument_key="reference",
        data_kind="bar",
        duration_ns="300000000000",
        price_type="last",
        aggregation_type="external",
        required_provider_capability_id=provider.BINANCE_FIVE_MINUTE_CAPABILITY_ID,
    )
    plan = adapter.plan(
        acquisition.ProviderPlanningRequest(
            data_requirements_id="b" * 64,
            source_binding_id="sealed-source/v1",
            provider_adapter_id=provider.BINANCE_ADAPTER_ID,
            provider_capability_id=provider.BINANCE_CAPABILITY_ID,
            venue="BINANCE",
            market_type="spot",
            instrument_selectors=(selector,),
            streams=(stream,),
            required_metadata_field_ids=("price_precision",),
            window=_window(),
            acquisition_policy_ref="binance-archive-rest/v1",
        )
    )

    assert adapter.adapter_id == "binance_spot_public/v1"
    assert plan.items[0].provider_symbol == "BTCUSDT"
    assert plan.items[0].provider_interval == "5m"
    assert plan.items[0].instrument_id == "BTCUSDT.BINANCE"
    assert plan.items[0].resolution_error is None
    assert plan.exchange_info_body == exchange_info

    unresolved = adapter.plan(
        acquisition.ProviderPlanningRequest(
            data_requirements_id="b" * 64,
            source_binding_id="sealed-source/v1",
            provider_adapter_id=provider.BINANCE_ADAPTER_ID,
            provider_capability_id=provider.BINANCE_CAPABILITY_ID,
            venue="BINANCE",
            market_type="spot",
            instrument_selectors=(
                acquisition.ProviderSelectorView(
                    instrument_key="missing",
                    roles=("tradable",),
                    selector_schema_version=provider.BINANCE_SELECTOR_SCHEMA,
                    selector_payload_sha256="c" * 64,
                    selector_payload={"base_asset": "ETH", "quote_asset": "EUR"},
                ),
            ),
            streams=(
                acquisition.ProviderStreamView(
                    stream_id="missing-bars",
                    instrument_key="missing",
                    data_kind="bar",
                    duration_ns="300000000000",
                    price_type="last",
                    aggregation_type="external",
                    required_provider_capability_id=(
                        provider.BINANCE_FIVE_MINUTE_CAPABILITY_ID
                    ),
                ),
            ),
            required_metadata_field_ids=("price_precision",),
            window=_window(),
            acquisition_policy_ref="binance-archive-rest/v1",
        )
    )
    policy = acquisition.AcquisitionStoragePolicy(
        generation_root=tmp_path,
        acquisition_policy_ref="binance-archive-rest/v1",
        minimum_free_after_bytes=25_000_000_000,
    )
    with acquisition.StagingArtifactStore(tmp_path) as store:
        fetched = adapter.fetch(unresolved, policy, artifact_store=store)
    assert fetched.candidates == ()
    assert fetched.child_outcomes[0].outcome.value != 0
    providers = _module("ntv4.validation.providers")
    assert providers.BinanceSpotPublicAdapter is provider.BinanceSpotPublicAdapter


def test_strict_adapter_uses_shared_active_spot_resolution_primitive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = _module("ntv4.validation.providers.binance_spot_public")
    exchange_info = (
        Path(__file__).with_name("fixtures") / "binance/exchange-info.json"
    ).read_bytes()
    calls: list[tuple[object, str]] = []
    original = binance_public.resolve_active_spot_pairs

    def recording(
        document: object,
        *,
        quote_asset: str,
        normalize_base: object,
    ) -> list[tuple[str, str]]:
        calls.append((document, quote_asset))
        return original(
            document,
            quote_asset=quote_asset,
            normalize_base=normalize_base,
        )

    monkeypatch.setattr(binance_public, "resolve_active_spot_pairs", recording)
    adapter = provider.BinanceSpotPublicAdapter(
        exchange_info_response=provider.RawHttpResponse(
            provider.BINANCE_SPOT_INFO,
            200,
            {"Content-Type": "application/json"},
            exchange_info,
        ),
        archive_request=lambda _url: pytest.fail("resolution fetched an archive"),
        rest_request=lambda _url, _params: pytest.fail("resolution fetched REST"),
        sleep=lambda _seconds: None,
    )

    assert adapter._resolve_symbol("BTC", "USDT") == "BTCUSDT"
    assert len(calls) == 1
    assert calls[0][1] == "USDT"


def test_strict_adapter_rejects_ambiguous_active_spot_metadata() -> None:
    provider = _module("ntv4.validation.providers.binance_spot_public")
    body = json.dumps(
        {
            "symbols": [
                {
                    "symbol": "BTCUSDT",
                    "status": "TRADING",
                    "baseAsset": "BTC",
                    "quoteAsset": "USDT",
                    "isSpotTradingAllowed": True,
                },
                {
                    "symbol": "XBTUSDT",
                    "status": "TRADING",
                    "baseAsset": "BTC",
                    "quoteAsset": "USDT",
                    "isSpotTradingAllowed": True,
                },
            ]
        },
        separators=(",", ":"),
    ).encode()
    adapter = provider.BinanceSpotPublicAdapter(
        exchange_info_response=provider.RawHttpResponse(
            provider.BINANCE_SPOT_INFO,
            200,
            {"Content-Type": "application/json"},
            body,
        ),
        archive_request=lambda _url: pytest.fail("resolution fetched an archive"),
        rest_request=lambda _url, _params: pytest.fail("resolution fetched REST"),
        sleep=lambda _seconds: None,
    )

    with pytest.raises(ValueError, match="ambiguous|metadata|selector"):
        adapter._resolve_symbol("BTC", "USDT")


def test_binance_plan_dataclasses_reject_forged_external_values() -> None:
    provider = _module("ntv4.validation.providers.binance_spot_public")
    with pytest.raises(ValueError, match="stream|symbol|resolved|plan"):
        provider.BinancePlanItem(
            stream_id="",
            provider_symbol="btc/usdt",
            provider_interval="5m",
            instrument_id="forged",
            duration_ns="300000000000",
            venue="BINANCE",
            market_type="spot",
            resolution_error=None,
        )
    with pytest.raises(ValueError, match="hash|plan|binding|item"):
        provider.BinancePlan(
            data_requirements_id="not-a-hash",
            window=_window(),
            exchange_info_body=b"{}",
            exchange_info_sha256="0" * 64,
            upstream_binding_sha256="1" * 64,
            items=(),
        )


def test_binance_result_dataclasses_reject_inconsistent_external_values() -> None:
    provider = _module("ntv4.validation.providers.binance_spot_public")
    with pytest.raises(ValueError, match="status|outcome|result"):
        provider.RestPageResult(
            status=provider.RestPageStatus.SUCCESS,
            outcome=OutcomeCode.DATA_VALIDATION_FAILURE,
            rows=(),
            responses=(),
            errors=(),
        )
    with pytest.raises(ValueError, match="archive|verified|status"):
        provider.ArchiveArtifact(
            cadence=provider.ArchiveCadence.DAILY,
            period="2025-01-01",
            zip_url=provider.build_archive_url(
                "BTCUSDT",
                "5m",
                provider.ArchiveCadence.DAILY,
                "2025-01-01",
            ),
            responses=(),
            verified=None,
            status=provider.SourceStatus.VERIFIED,
        )
