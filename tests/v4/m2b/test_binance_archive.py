from __future__ import annotations

import base64
from dataclasses import fields, is_dataclass, replace
from io import BytesIO
import importlib
import json
from pathlib import Path
import stat
from types import ModuleType
import zipfile

import pytest

from ntv4.validation.acquisition import (
    AcquisitionStoragePolicy,
    ProviderPlanningRequest,
    ProviderSelectorView,
    ProviderStreamView,
    StagingArtifactStore,
)
from ntv4.validation.outcomes import OutcomeCode
from ntv4.validation.storage import ExactRatio, StorageObservationProfile
from ntv4.validation.window import (
    RESOLVED_WINDOW_SCHEMA_VERSION,
    ResolvedWindow,
    WindowMode,
)


FIXTURES = Path(__file__).with_name("fixtures") / "binance"


def _storage_profile() -> StorageObservationProfile:
    return StorageObservationProfile(
        schema_version="nt-v4-storage-observation-profile/v1",
        profile_id="fixture-observation-v1",
        canonical_sha256="a" * 64,
        evidence=(),
        retained_bytes_per_row=ExactRatio(211, 1),
        retained_materialization_count=3,
        canonical_trace_bytes_per_evaluation=ExactRatio(12, 1),
        compression_ratio=ExactRatio(1, 2),
        planning_margin=ExactRatio(13, 10),
        fixed_evidence_bytes=100,
    )


def _module() -> ModuleType:
    try:
        return importlib.import_module("ntv4.validation.providers.binance_spot_public")
    except ModuleNotFoundError as exc:
        pytest.fail(f"Binance provider adapter is not implemented: {exc}")


def _valid_zip() -> bytes:
    return base64.b64decode(
        (FIXTURES / "BTCUSDT-5m-2026-01-01.zip.b64").read_text().strip(),
        validate=True,
    )


def _checksum() -> bytes:
    return (FIXTURES / "BTCUSDT-5m-2026-01-01.zip.CHECKSUM").read_bytes()


def _zip_with_members(*members: tuple[str, bytes, int]) -> bytes:
    output = BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, body, mode in members:
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = mode << 16
            archive.writestr(info, body)
    return output.getvalue()


def _window(
    *, start_ns: int, end_ns: int, alignment_ns: int = 300_000_000_000
) -> ResolvedWindow:
    from ntv4.validation.window import ns_to_rfc3339_utc

    return ResolvedWindow(
        schema_version=RESOLVED_WINDOW_SCHEMA_VERSION,
        mode=WindowMode.EXPLICIT,
        start_utc=ns_to_rfc3339_utc(start_ns),
        end_exclusive_utc=ns_to_rfc3339_utc(end_ns),
        start_ns=str(start_ns),
        end_exclusive_ns=str(end_ns),
        resolution_time_utc="2026-01-02T00:00:00Z",
        resolution_time_ns="1767312000000000000",
        settle_buffer_seconds=0,
        settled_through_ns="1767312000000000000",
        cutoff_alignment_ns=str(alignment_ns),
        lookback=None,
    )


def _adapter(
    archive_request: object,
    rest_request: object,
    *,
    retry_policy: object | None = None,
    archive_resource_limits: object | None = None,
    head_content_length: object | None = None,
    current_free_bytes: object | None = None,
    archive_preflight_probe: object | None = None,
    retrieval_clock: object | None = None,
    storage_observation_profile: object | None = None,
    expected_actor_evaluations: object | None = None,
    simulation_requirements_id: object | None = None,
) -> object:
    provider = _module()
    optional: dict[str, object] = {}
    if archive_resource_limits is not None:
        optional["archive_resource_limits"] = archive_resource_limits
    if archive_preflight_probe is not None:
        optional["archive_preflight_probe"] = archive_preflight_probe
    if retrieval_clock is not None:
        optional["retrieval_clock"] = retrieval_clock
    if storage_observation_profile is not None:
        optional["storage_observation_profile"] = storage_observation_profile
    if expected_actor_evaluations is not None:
        optional["expected_actor_evaluations"] = expected_actor_evaluations
    if simulation_requirements_id is not None:
        optional["simulation_requirements_id"] = simulation_requirements_id
    return provider.BinanceSpotPublicAdapter(
        exchange_info_response=provider.RawHttpResponse(
            final_url=provider.BINANCE_SPOT_INFO,
            status=200,
            headers={"Content-Type": "application/json"},
            body=(FIXTURES / "exchange-info.json").read_bytes(),
        ),
        archive_request=archive_request,
        rest_request=rest_request,
        sleep=lambda _seconds: None,
        retry_policy=retry_policy,
        head_content_length=(
            head_content_length
            if head_content_length is not None
            else lambda _url: 4_096
        ),
        current_free_bytes=(
            current_free_bytes
            if current_free_bytes is not None
            else lambda _root: 100_000_000_000
        ),
        **optional,
    )


def _plan(
    adapter: object,
    window: ResolvedWindow,
    *,
    policy_ref: str = "binance-archive-rest/v1",
) -> object:
    return adapter.plan(_planning_request(window, policy_ref=policy_ref))


def _planning_request(
    window: ResolvedWindow,
    *,
    policy_ref: str = "binance-archive-rest/v1",
) -> ProviderPlanningRequest:
    provider = _module()
    return ProviderPlanningRequest(
        data_requirements_id="d" * 64,
        source_binding_id="sealed-source/v1",
        provider_adapter_id=provider.BINANCE_ADAPTER_ID,
        provider_capability_id=provider.BINANCE_CAPABILITY_ID,
        venue="BINANCE",
        market_type="spot",
        instrument_selectors=(
            ProviderSelectorView(
                instrument_key="reference",
                roles=("reference",),
                selector_schema_version=provider.BINANCE_SELECTOR_SCHEMA,
                selector_payload_sha256="e" * 64,
                selector_payload={"base_asset": "BTC", "quote_asset": "USDT"},
            ),
        ),
        streams=(
            ProviderStreamView(
                stream_id="reference-bars",
                instrument_key="reference",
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
        window=window,
        acquisition_policy_ref=policy_ref,
    )


def _policy(tmp_path: Path, policy_ref: str = "binance-archive-rest/v1") -> object:
    return AcquisitionStoragePolicy(
        generation_root=tmp_path,
        acquisition_policy_ref=policy_ref,
        minimum_free_after_bytes=25_000_000_000,
    )


def _fetch(adapter: object, plan: object, policy: object) -> object:
    with StagingArtifactStore(policy.generation_root) as store:
        return adapter.fetch(plan, policy, artifact_store=store)


def test_archive_url_templates_are_exact_and_date_validated() -> None:
    provider = _module()
    assert provider.build_archive_url(
        "BTCUSDT", "5m", provider.ArchiveCadence.MONTHLY, "2026-01"
    ) == (
        "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/5m/"
        "BTCUSDT-5m-2026-01.zip"
    )
    daily = provider.build_archive_url(
        "BTCUSDT", "1h", provider.ArchiveCadence.DAILY, "2024-02-29"
    )
    assert daily == (
        "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1h/"
        "BTCUSDT-1h-2024-02-29.zip"
    )
    assert provider.checksum_url(daily) == f"{daily}.CHECKSUM"

    for symbol, interval, period in (
        ("btcUSDT", "5m", "2026-01"),
        ("BTC/USDT", "5m", "2026-01"),
        ("BTCUSDT", "15m", "2026-01"),
        ("BTCUSDT", "5m", "2026-02-30"),
        ("BTCUSDT", "5m", "2026-1"),
    ):
        with pytest.raises(ValueError, match="symbol|interval|period|date"):
            provider.build_archive_url(
                symbol,
                interval,
                provider.ArchiveCadence.DAILY,
                period,
            )


@pytest.mark.parametrize(
    "candidate",
    (
        "http://data.binance.vision/data/spot/daily/klines/BTCUSDT/5m/BTCUSDT-5m-2026-01-01.zip",
        "https://evil.example/data/spot/daily/klines/BTCUSDT/5m/BTCUSDT-5m-2026-01-01.zip",
        "https://data.binance.vision:444/data/spot/daily/klines/BTCUSDT/5m/BTCUSDT-5m-2026-01-01.zip",
        "https://user@data.binance.vision/data/spot/daily/klines/BTCUSDT/5m/BTCUSDT-5m-2026-01-01.zip",
        "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/5m/OTHER-5m-2026-01-01.zip",
        "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/5m/BTCUSDT-5m-2026-01-01.zip?x=1",
        "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/5m/BTCUSDT-5m-2026-01-01.zip#x",
        "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/5m/%42TCUSDT-5m-2026-01-01.zip",
        "HTTPS://data.binance.vision/data/spot/daily/klines/BTCUSDT/5m/BTCUSDT-5m-2026-01-01.zip",
        "https://DATA.BINANCE.VISION/data/spot/daily/klines/BTCUSDT/5m/BTCUSDT-5m-2026-01-01.zip",
        "https://data.binance.vision:/data/spot/daily/klines/BTCUSDT/5m/BTCUSDT-5m-2026-01-01.zip",
    ),
)
def test_archive_url_validator_denies_host_port_userinfo_query_fragment_and_path(
    candidate: str,
) -> None:
    provider = _module()
    with pytest.raises(ValueError, match="archive URL|allowlist|path"):
        provider.validate_archive_url(candidate)


def test_redirect_or_changed_final_url_is_fatal() -> None:
    provider = _module()
    planned = provider.build_archive_url(
        "BTCUSDT", "5m", provider.ArchiveCadence.DAILY, "2026-01-01"
    )
    with pytest.raises(ValueError, match="redirect"):
        provider.validate_response_route(planned, planned, 302)
    with pytest.raises(ValueError, match="redirect|final URL"):
        provider.validate_response_route(
            planned,
            planned.replace("data.binance.vision", "evil.example"),
            200,
        )


def test_checksum_grammar_is_one_lowercase_record_bound_to_zip_basename() -> None:
    provider = _module()
    assert (
        provider.parse_checksum(_checksum(), "BTCUSDT-5m-2026-01-01.zip")
        == "7c09bcdd03f0aac0b8b6787b71b77522199a7c23697047981a7faf3fa42c2a9e"
    )

    invalid = (
        _checksum().upper(),
        b"\xef\xbb\xbf" + _checksum(),
        _checksum() + b"# comment\n",
        _checksum().replace(b"  ", b" "),
        _checksum().replace(b"BTCUSDT", b"../BTCUSDT"),
        _checksum().replace(b"BTCUSDT", b"OTHER"),
    )
    for body in invalid:
        with pytest.raises(ValueError, match="checksum"):
            provider.parse_checksum(body, "BTCUSDT-5m-2026-01-01.zip")


def test_archive_digest_is_verified_before_zip_parser_is_opened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = _module()

    def forbidden_zip_open(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("ZIP parser must not run before checksum verification")

    monkeypatch.setattr(provider.zipfile, "ZipFile", forbidden_zip_open)
    with pytest.raises(ValueError, match="digest|checksum"):
        provider.verify_and_extract_archive(
            b"tampered",
            _checksum(),
            zip_basename="BTCUSDT-5m-2026-01-01.zip",
            expected_csv_member="BTCUSDT-5m-2026-01-01.csv",
        )


def test_verified_zip_contains_exactly_one_safe_planned_csv_member() -> None:
    provider = _module()
    extracted = provider.verify_and_extract_archive(
        _valid_zip(),
        _checksum(),
        zip_basename="BTCUSDT-5m-2026-01-01.zip",
        expected_csv_member="BTCUSDT-5m-2026-01-01.csv",
    )
    assert extracted.member_bytes.startswith(b"1735689600000000,100.0")
    assert extracted.zip_sha256 == (
        "7c09bcdd03f0aac0b8b6787b71b77522199a7c23697047981a7faf3fa42c2a9e"
    )
    assert extracted.checksum_bytes == _checksum()
    assert extracted.zip_bytes == _valid_zip()

    unsafe_archives = (
        _zip_with_members(("../expected.csv", b"x", stat.S_IFREG | 0o644)),
        _zip_with_members(
            ("BTCUSDT-5m-2026-01-01.csv", b"x", stat.S_IFREG | 0o644),
            ("extra.csv", b"x", stat.S_IFREG | 0o644),
        ),
        _zip_with_members(
            ("BTCUSDT-5m-2026-01-01.csv", b"target", stat.S_IFLNK | 0o777),
        ),
    )
    for archive in unsafe_archives:
        digest = __import__("hashlib").sha256(archive).hexdigest()
        checksum = f"{digest}  unsafe.zip\n".encode()
        with pytest.raises(ValueError, match="member|unsafe|ZIP"):
            provider.verify_and_extract_archive(
                archive,
                checksum,
                zip_basename="unsafe.zip",
                expected_csv_member="BTCUSDT-5m-2026-01-01.csv",
            )


def test_archive_extraction_requires_injected_resource_and_row_limits() -> None:
    provider = _module()
    archive = _valid_zip()
    limits = provider.ArchiveResourceLimits(
        maximum_compressed_bytes=len(archive),
        maximum_uncompressed_bytes=128,
        maximum_compression_ratio=10,
        maximum_rows=1,
    )
    verified = provider.verify_and_extract_archive(
        archive,
        _checksum(),
        zip_basename="BTCUSDT-5m-2026-01-01.zip",
        expected_csv_member="BTCUSDT-5m-2026-01-01.csv",
        resource_limits=limits,
    )
    assert verified.row_count == 1

    with pytest.raises(ValueError, match="compressed|resource|limit|size"):
        provider.verify_and_extract_archive(
            archive,
            _checksum(),
            zip_basename="BTCUSDT-5m-2026-01-01.zip",
            expected_csv_member="BTCUSDT-5m-2026-01-01.csv",
            resource_limits=provider.ArchiveResourceLimits(
                maximum_compressed_bytes=len(archive) - 1,
                maximum_uncompressed_bytes=128,
                maximum_compression_ratio=10,
                maximum_rows=1,
            ),
        )


def test_zip_ratio_and_actual_streamed_bytes_are_bounded() -> None:
    provider = _module()
    member = "BTCUSDT-5m-2025-01-01.csv"
    bomb = BytesIO()
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, b"1," * 10_000)
    body = bomb.getvalue()
    checksum = f"{__import__('hashlib').sha256(body).hexdigest()}  bomb.zip\n".encode()
    with pytest.raises(ValueError, match="ratio|uncompressed|row|limit"):
        provider.verify_and_extract_archive(
            body,
            checksum,
            zip_basename="bomb.zip",
            expected_csv_member=member,
            resource_limits=provider.ArchiveResourceLimits(
                maximum_compressed_bytes=len(body),
                maximum_uncompressed_bytes=25_000,
                maximum_compression_ratio=2,
                maximum_rows=2,
            ),
        )


def test_monthly_daily_rest_precedence_never_falls_through_on_integrity_failure() -> (
    None
):
    provider = _module()
    verified_month = provider.SourceAttempt("monthly", provider.SourceStatus.VERIFIED)
    missing_month = provider.SourceAttempt("monthly", provider.SourceStatus.NOT_FOUND)
    failed_month = provider.SourceAttempt("monthly", provider.SourceStatus.FAILED)
    verified_day = provider.SourceAttempt("daily", provider.SourceStatus.VERIFIED)
    missing_day = provider.SourceAttempt("daily", provider.SourceStatus.NOT_FOUND)
    failed_day = provider.SourceAttempt("daily", provider.SourceStatus.FAILED)
    rest = provider.SourceAttempt("rest", provider.SourceStatus.VERIFIED)

    assert provider.select_source(verified_month, (), None).kind == "monthly"
    assert provider.select_source(missing_month, (verified_day,), rest).kind == "daily"
    assert provider.select_source(missing_month, (missing_day,), rest).kind == "rest"
    with pytest.raises(ValueError, match="fail|retry"):
        provider.select_source(failed_month, (verified_day,), rest)
    with pytest.raises(ValueError, match="fail|retry"):
        provider.select_source(missing_month, (failed_day,), rest)


def test_registered_adapter_fetches_verified_daily_archive_offline(
    tmp_path: Path,
) -> None:
    provider = _module()
    zip_body = base64.b64decode(
        (FIXTURES / "BTCUSDT-5m-2025-01-01.zip.b64").read_text().strip(),
        validate=True,
    )
    checksum_body = (FIXTURES / "BTCUSDT-5m-2025-01-01.zip.CHECKSUM").read_bytes()
    archive_calls: list[str] = []

    def archive_request(url: str) -> object:
        archive_calls.append(url)
        return provider.RawHttpResponse(
            final_url=url,
            status=200,
            headers={"Content-Type": "application/octet-stream"},
            body=checksum_body if url.endswith(".CHECKSUM") else zip_body,
        )

    adapter = provider.BinanceSpotPublicAdapter(
        exchange_info_response=provider.RawHttpResponse(
            final_url=provider.BINANCE_SPOT_INFO,
            status=200,
            headers={"Content-Type": "application/json"},
            body=(FIXTURES / "exchange-info.json").read_bytes(),
        ),
        archive_request=archive_request,
        rest_request=lambda _url, _params: (_ for _ in ()).throw(
            AssertionError("complete verified archive must not use REST")
        ),
        sleep=lambda _seconds: None,
    )
    window = ResolvedWindow(
        schema_version=RESOLVED_WINDOW_SCHEMA_VERSION,
        mode=WindowMode.EXPLICIT,
        start_utc="2025-01-01T00:00:00Z",
        end_exclusive_utc="2025-01-01T00:05:00Z",
        start_ns="1735689600000000000",
        end_exclusive_ns="1735689900000000000",
        resolution_time_utc="2025-01-02T00:00:00Z",
        resolution_time_ns="1735776000000000000",
        settle_buffer_seconds=0,
        settled_through_ns="1735776000000000000",
        cutoff_alignment_ns="300000000000",
        lookback=None,
    )
    plan = adapter.plan(
        ProviderPlanningRequest(
            data_requirements_id="d" * 64,
            source_binding_id="sealed-source/v1",
            provider_adapter_id=provider.BINANCE_ADAPTER_ID,
            provider_capability_id=provider.BINANCE_CAPABILITY_ID,
            venue="BINANCE",
            market_type="spot",
            instrument_selectors=(
                ProviderSelectorView(
                    instrument_key="reference",
                    roles=("reference",),
                    selector_schema_version=provider.BINANCE_SELECTOR_SCHEMA,
                    selector_payload_sha256="e" * 64,
                    selector_payload={"base_asset": "BTC", "quote_asset": "USDT"},
                ),
            ),
            streams=(
                ProviderStreamView(
                    stream_id="reference-bars",
                    instrument_key="reference",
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
            window=window,
            acquisition_policy_ref="binance-archive-rest/v1",
        )
    )
    result = _fetch(
        adapter,
        plan,
        AcquisitionStoragePolicy(
            generation_root=tmp_path,
            acquisition_policy_ref="binance-archive-rest/v1",
            minimum_free_after_bytes=25_000_000_000,
        ),
    )

    assert result.child_outcomes[0].outcome is OutcomeCode.SUCCESS
    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.instrument_id == "BTCUSDT.BINANCE"
    assert candidate.source_open_ns == "1735689600000000000"
    assert candidate.source_unit_ns == "1000"
    assert candidate.close == "101.0"
    assert [url.rsplit("/", 1)[-1] for url in archive_calls] == [
        "BTCUSDT-5m-2025-01-01.zip.CHECKSUM",
        "BTCUSDT-5m-2025-01-01.zip",
    ]


def test_plan_binds_policy_and_enumerates_every_archive_and_checksum_url() -> None:
    provider = _module()
    adapter = _adapter(
        lambda _url: (_ for _ in ()).throw(AssertionError("plan downloaded bytes")),
        lambda _url, _params: (_ for _ in ()).throw(
            AssertionError("plan downloaded REST bytes")
        ),
    )
    start = 1_735_689_600_000_000_000
    plan = _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000))

    assert plan.acquisition_policy_ref == "binance-archive-rest/v1"
    assert len(plan.items[0].archive_requests) == 1
    request = plan.items[0].archive_requests[0]
    assert request.cadence is provider.ArchiveCadence.DAILY
    assert request.zip_url.endswith("/BTCUSDT-5m-2025-01-01.zip")
    assert request.checksum_url == f"{request.zip_url}.CHECKSUM"


def _offline_planning_inputs() -> tuple[object, ProviderPlanningRequest]:
    def denied(*_args: object) -> None:
        pytest.fail("planning attempted a transport callback")

    adapter = _adapter(denied, denied, head_content_length=denied)
    start = 1_735_689_600_000_000_000
    return adapter, _planning_request(
        _window(start_ns=start, end_ns=start + 300_000_000_000)
    )


@pytest.mark.parametrize(
    ("fault", "error", "message"),
    [
        ("type", TypeError, "exact ProviderPlanningRequest"),
        ("adapter", ValueError, "adapter identity mismatch"),
        ("policy", ValueError, "unsupported Binance acquisition policy"),
        ("schema", ValueError, "unsupported provider selector schema"),
        ("shape", ValueError, "invalid shape"),
        ("base", ValueError, "asset is invalid"),
        ("quote", ValueError, "asset is invalid"),
    ],
)
def test_offline_plan_rejects_invalid_inputs(
    fault: str, error: type[Exception], message: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter, request = _offline_planning_inputs()

    def deny_resolution(*_args: object) -> None:
        pytest.fail("invalid planning input reached symbol resolution")

    monkeypatch.setattr(adapter, "_resolve_symbol", deny_resolution)
    (selector,) = request.instrument_selectors
    if fault == "type":
        request = object()
    elif fault == "adapter":
        request = replace(request, provider_adapter_id="other/v1")
    elif fault == "policy":
        request = replace(request, acquisition_policy_ref="other/v1")
    else:
        if fault == "schema":
            selector = replace(selector, selector_schema_version="other/v1")
        else:
            payload = dict(selector.selector_payload)
            if fault == "shape":
                payload["extra"] = "unknown"
            elif fault == "base":
                payload["base_asset"] = ""
            else:
                payload["quote_asset"] = 123
            selector = replace(selector, selector_payload=payload)
        request = replace(request, instrument_selectors=(selector,))
    with pytest.raises(error, match=message):
        adapter.plan(request)


@pytest.mark.parametrize(
    ("missing_key", "unsupported", "expected"),
    [
        (True, False, "selector-not-found,instrument-not-listed"),
        (False, True, "interval-not-supported"),
        (True, True, "selector-not-found,instrument-not-listed,interval-not-supported"),
    ],
)
def test_offline_plan_never_schedules_unresolved_streams(
    missing_key: bool, unsupported: bool, expected: str
) -> None:
    adapter, request = _offline_planning_inputs()
    (original,) = request.streams
    changed = replace(
        original,
        stream_id="second",
        instrument_key="absent" if missing_key else original.instrument_key,
        duration_ns="900000000000" if unsupported else original.duration_ns,
    )
    plan = adapter.plan(replace(request, streams=(original, changed)))
    resolved, unresolved = plan.items
    assert resolved.stream_id == original.stream_id and resolved.archive_requests
    assert unresolved.stream_id == "second"
    assert unresolved.resolution_error == expected
    assert unresolved.archive_requests == ()
    if missing_key:
        assert unresolved.provider_symbol is None and unresolved.instrument_id is None
    if unsupported:
        assert unresolved.provider_interval is None


def test_fetch_reconstructs_plan_and_enforces_policy_identity(tmp_path: Path) -> None:
    adapter = _adapter(
        lambda _url: (_ for _ in ()).throw(AssertionError("policy mismatch fetched")),
        lambda _url, _params: (_ for _ in ()).throw(
            AssertionError("policy mismatch repaired")
        ),
    )
    start = 1_735_689_600_000_000_000
    plan = _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000))
    object.__setattr__(plan, "exchange_info_sha256", "0" * 64)
    with pytest.raises(ValueError, match="plan|metadata|hash|identity"):
        _fetch(adapter, plan, _policy(tmp_path))

    plan = _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000))
    with pytest.raises(ValueError, match="policy|plan"):
        _fetch(adapter, plan, _policy(tmp_path, "different-policy/v1"))


def test_missing_checksum_is_integrity_failure_and_never_falls_through_to_rest(
    tmp_path: Path,
) -> None:
    provider = _module()
    zip_body = base64.b64decode(
        (FIXTURES / "BTCUSDT-5m-2025-01-01.zip.b64").read_text().strip(),
        validate=True,
    )
    rest_calls: list[object] = []

    def archive_request(url: str) -> object:
        return provider.RawHttpResponse(
            final_url=url,
            status=404 if url.endswith(".CHECKSUM") else 200,
            headers={},
            body=b"" if url.endswith(".CHECKSUM") else zip_body,
        )

    def rest_request(url: str, params: dict[str, str]) -> object:
        rest_calls.append((url, params))
        return provider.RawHttpResponse(url, 200, {}, b"[]")

    adapter = _adapter(archive_request, rest_request)
    start = 1_735_689_600_000_000_000
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )
    assert result.child_outcomes[0].outcome is OutcomeCode.SOURCE_ARTIFACT_MISMATCH
    assert rest_calls == []


def test_verified_monthly_gap_attempts_daily_archives_before_rest(
    tmp_path: Path,
) -> None:
    provider = _module()
    member = "BTCUSDT-5m-2025-01.csv"
    row = b"1735689600000000,100,102,99,101,3,1735689899999999,0,1,0,0,0\n"
    monthly_zip = _zip_with_members((member, row, stat.S_IFREG | 0o644))
    monthly_digest = __import__("hashlib").sha256(monthly_zip).hexdigest()
    calls: list[str] = []

    def archive_request(url: str) -> object:
        calls.append(url)
        basename = url.removesuffix(".CHECKSUM").rsplit("/", 1)[-1]
        if "2025-01.zip" in url:
            body = (
                f"{monthly_digest}  {basename}\n".encode()
                if url.endswith(".CHECKSUM")
                else monthly_zip
            )
            return provider.RawHttpResponse(url, 200, {}, body)
        if url.endswith(".CHECKSUM"):
            return provider.RawHttpResponse(
                url,
                200,
                {},
                f"{'0' * 64}  {basename}\n".encode(),
            )
        return provider.RawHttpResponse(url, 404, {}, b"")

    rest_calls: list[str] = []

    def rest_request(url: str, _params: dict[str, str]) -> object:
        rest_calls.append(url)
        return provider.RawHttpResponse(url, 200, {}, b"[]")

    adapter = _adapter(
        archive_request,
        rest_request,
        current_free_bytes=lambda _root: 1_000_000_000_000,
    )
    start = 1_735_689_600_000_000_000
    end = 1_738_368_000_000_000_000
    result = _fetch(
        adapter, _plan(adapter, _window(start_ns=start, end_ns=end)), _policy(tmp_path)
    )

    archive_artifacts = tuple(
        artifact
        for artifact in result.artifacts
        if type(artifact) is provider.ArchiveArtifact
    )
    assert {artifact.cadence for artifact in archive_artifacts} == {
        provider.ArchiveCadence.MONTHLY,
        provider.ArchiveCadence.DAILY,
    }
    preflight = next(
        artifact
        for artifact in result.artifacts
        if type(artifact) is provider.BinanceDiskPreflightResult
    )
    retained_zip_bytes = sum(
        response.body_reference.size_bytes
        for artifact in archive_artifacts
        for response in artifact.responses
        if not response.request_url.endswith(".CHECKSUM")
    )
    retained_checksum_bytes = sum(
        response.body_reference.size_bytes
        for artifact in archive_artifacts
        for response in artifact.responses
        if response.request_url.endswith(".CHECKSUM")
    )
    retained_member_bytes = sum(
        artifact.verified.member_reference.size_bytes
        for artifact in archive_artifacts
        if artifact.verified is not None
    )
    assert preflight.component_bytes["archive_zip"] >= retained_zip_bytes
    assert preflight.component_bytes["archive_checksum"] >= retained_checksum_bytes
    assert preflight.component_bytes["archive_member"] >= retained_member_bytes

    first_rest = (
        len(calls)
        if not rest_calls
        else next(
            index
            for index, value in enumerate(calls + rest_calls)
            if value in rest_calls
        )
    )
    daily_positions = [index for index, url in enumerate(calls) if "/daily/" in url]
    assert daily_positions
    assert min(daily_positions) < first_rest


def test_archive_csv_validation_failure_retries_before_terminal_failure(
    tmp_path: Path,
) -> None:
    provider = _module()
    name = "BTCUSDT-5m-2025-01-01.csv"
    malformed = _zip_with_members((name, b"not,a,kline\n", stat.S_IFREG | 0o644))
    valid = base64.b64decode(
        (FIXTURES / "BTCUSDT-5m-2025-01-01.zip.b64").read_text().strip(),
        validate=True,
    )
    zip_calls = 0
    checksum_calls = 0

    def archive_request(url: str) -> object:
        nonlocal zip_calls, checksum_calls
        basename = url.removesuffix(".CHECKSUM").rsplit("/", 1)[-1]
        if url.endswith(".CHECKSUM"):
            checksum_calls += 1
            body = malformed if checksum_calls == 1 else valid
            digest = __import__("hashlib").sha256(body).hexdigest()
            return provider.RawHttpResponse(
                url,
                200,
                {},
                f"{digest}  {basename}\n".encode(),
            )
        zip_calls += 1
        return provider.RawHttpResponse(
            url,
            200,
            {},
            malformed if zip_calls == 1 else valid,
        )

    adapter = _adapter(
        archive_request,
        lambda _url, _params: (_ for _ in ()).throw(
            AssertionError("CSV retry must not fall through to REST")
        ),
        retry_policy=provider.RetryPolicy(2, 0, 1),
    )
    start = 1_735_689_600_000_000_000
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )
    assert result.child_outcomes[0].outcome is OutcomeCode.SUCCESS
    assert zip_calls == checksum_calls == 2


def test_partial_trailing_bar_is_excluded_without_poisoning_complete_coverage(
    tmp_path: Path,
) -> None:
    provider = _module()
    name = "BTCUSDT-5m-2025-01-01.csv"
    rows = (
        b"1735689600000000,100,102,99,101,3,1735689899999999,0,1,0,0,0\n"
        b"1735689900000000,101,103,100,102,4,1735690199999999,0,1,0,0,0\n"
    )
    archive = _zip_with_members((name, rows, stat.S_IFREG | 0o644))
    digest = __import__("hashlib").sha256(archive).hexdigest()

    def archive_request(url: str) -> object:
        basename = url.removesuffix(".CHECKSUM").rsplit("/", 1)[-1]
        body = (
            f"{digest}  {basename}\n".encode() if url.endswith(".CHECKSUM") else archive
        )
        return provider.RawHttpResponse(url, 200, {}, body)

    adapter = _adapter(
        archive_request,
        lambda _url, _params: (_ for _ in ()).throw(
            AssertionError("complete first bar does not require REST")
        ),
    )
    start = 1_735_689_600_000_000_000
    result = _fetch(
        adapter,
        _plan(
            adapter,
            _window(
                start_ns=start,
                end_ns=start + 420_000_000_000,
                alignment_ns=60_000_000_000,
            ),
        ),
        _policy(tmp_path),
    )
    assert result.child_outcomes[0].outcome is OutcomeCode.SUCCESS
    assert [candidate.source_open_ns for candidate in result.candidates] == [str(start)]


def test_prelisting_gap_uses_first_public_kline_evidence(
    tmp_path: Path,
) -> None:
    provider = _module()

    def archive_request(url: str) -> object:
        return provider.RawHttpResponse(url, 404, {}, b"")

    rest_calls: list[dict[str, str]] = []

    def rest_request(url: str, params: dict[str, str]) -> object:
        rest_calls.append(dict(params))
        body = (
            (FIXTURES / "rest-klines-page.json").read_bytes()
            if params.get("startTime") == "0"
            else b"[]"
        )
        return provider.RawHttpResponse(url, 200, {}, body)

    adapter = _adapter(archive_request, rest_request)
    start = 1_704_067_200_000_000_000
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )

    assert result.child_outcomes[0].outcome is OutcomeCode.SUCCESS
    assert result.candidates == ()
    assert any(
        call.get("startTime") == "0" and call.get("limit") == "1" for call in rest_calls
    )
    evidence = [
        artifact
        for artifact in result.artifacts
        if isinstance(artifact, provider.FirstPublicBarArtifact)
    ]
    assert evidence[0].evidence.first_public_open_ns == "1735689600000000000"


def test_valid_daily_rows_outside_partial_window_allow_prelisting_evidence(
    tmp_path: Path,
) -> None:
    provider = _module()
    period = "2025-01-01"
    member_name = f"BTCUSDT-5m-{period}.csv"
    later_open_us = 1_735_772_400_000_000
    later_close_us = later_open_us + 300_000_000 - 1
    archive = _zip_with_members(
        (
            member_name,
            (f"{later_open_us},100,102,99,101,3,{later_close_us},0,1,0,0,0\n").encode(),
            stat.S_IFREG | 0o644,
        )
    )
    digest = __import__("hashlib").sha256(archive).hexdigest()

    def archive_request(url: str) -> object:
        basename = url.removesuffix(".CHECKSUM").rsplit("/", 1)[-1]
        body = (
            f"{digest}  {basename}\n".encode() if url.endswith(".CHECKSUM") else archive
        )
        return provider.RawHttpResponse(url, 200, {}, body)

    first_public_ms = 1_735_736_400_000

    def rest_request(url: str, params: dict[str, str]) -> object:
        if params.get("startTime") != "0":
            return provider.RawHttpResponse(url, 200, {}, b"[]")
        row = [
            first_public_ms,
            "100",
            "102",
            "99",
            "101",
            "3",
            first_public_ms + 300_000 - 1,
            "0",
            1,
            "0",
            "0",
            "0",
        ]
        return provider.RawHttpResponse(
            url,
            200,
            {},
            json.dumps([row], separators=(",", ":")).encode(),
        )

    adapter = _adapter(archive_request, rest_request)
    start = 1_735_732_800_000_000_000
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )

    assert result.child_outcomes[0].outcome is OutcomeCode.SUCCESS
    assert result.candidates == ()
    first_public = [
        artifact
        for artifact in result.artifacts
        if isinstance(artifact, provider.FirstPublicBarArtifact)
    ]
    assert len(first_public) == 1
    assert first_public[0].evidence.first_public_open_ns == str(
        first_public_ms * 1_000_000
    )


def test_misaligned_archive_row_outside_partial_window_is_still_fatal() -> None:
    provider = _module()
    adapter = _adapter(
        lambda _url: pytest.fail("decoder fetched archive data"),
        lambda _url, _params: pytest.fail("decoder fetched REST data"),
    )
    start = 1_735_732_800_000_000_000
    plan = _plan(
        adapter,
        _window(start_ns=start, end_ns=start + 300_000_000_000),
    )
    opened_us = 1_735_772_400_000_001
    member = (
        f"{opened_us},100,102,99,101,3,{opened_us + 300_000_000 - 1},0,1,0,0,0\n"
    ).encode()
    verified = provider.VerifiedArchive(
        zip_bytes=b"zip",
        checksum_bytes=b"checksum",
        member_bytes=member,
        zip_sha256="a" * 64,
        member_sha256=__import__("hashlib").sha256(member).hexdigest(),
        row_count=1,
    )

    with pytest.raises(ValueError, match="align|interval"):
        adapter._decode_archive(
            plan,
            plan.items[0],
            provider.ArchiveCadence.DAILY,
            "2025-01-01",
            verified,
        )


def test_first_public_terminal_failure_is_always_retained_as_typed_artifact(
    tmp_path: Path,
) -> None:
    provider = _module()

    def archive_request(url: str) -> object:
        return provider.RawHttpResponse(url, 404, {}, b"")

    rest_calls = 0

    def rest_request(url: str, _params: dict[str, str]) -> object:
        nonlocal rest_calls
        rest_calls += 1
        if rest_calls == 1:
            return provider.RawHttpResponse(url, 200, {}, b"[]")
        raise TimeoutError("first-public timeout")

    adapter = _adapter(
        archive_request,
        rest_request,
        retry_policy=provider.RetryPolicy(1, 0, 1),
    )
    start = 1_735_689_600_000_000_000
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )

    failures = [
        artifact
        for artifact in result.artifacts
        if isinstance(artifact, provider.FirstPublicBarArtifact)
    ]
    assert result.child_outcomes[0].outcome is OutcomeCode.ACQUISITION_UNAVAILABLE
    assert len(failures) == 1
    assert failures[0].outcome is OutcomeCode.ACQUISITION_UNAVAILABLE
    assert failures[0].evidence is None
    assert failures[0].responses == ()
    assert failures[0].errors


def test_adapter_rest_repair_paginates_more_than_one_page(
    tmp_path: Path,
) -> None:
    provider = _module()
    start_ms = 1_735_689_600_000
    duration_ms = 300_000

    def archive_request(url: str) -> object:
        return provider.RawHttpResponse(url, 404, {}, b"")

    calls: list[dict[str, str]] = []

    def rest_request(url: str, params: dict[str, str]) -> object:
        calls.append(dict(params))
        cursor = int(params["startTime"])
        inclusive_end = int(params["endTime"])
        count = min(
            1000,
            max(0, ((inclusive_end - cursor) // duration_ms) + 1),
        )
        rows = [
            [
                cursor + (index * duration_ms),
                "100",
                "102",
                "99",
                "101",
                "3",
                cursor + ((index + 1) * duration_ms) - 1,
                "0",
                1,
                "0",
                "0",
                "0",
            ]
            for index in range(count)
        ]
        return provider.RawHttpResponse(
            url,
            200,
            {},
            json.dumps(rows, separators=(",", ":")).encode(),
        )

    adapter = _adapter(archive_request, rest_request)
    start_ns = start_ms * 1_000_000
    end_ns = start_ns + (1001 * duration_ms * 1_000_000)
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start_ns, end_ns=end_ns)),
        _policy(tmp_path),
    )
    assert result.child_outcomes[0].outcome is OutcomeCode.SUCCESS
    assert len(result.candidates) == 1001
    repair_calls = [call for call in calls if call.get("limit") == "1000"]
    assert [call["startTime"] for call in repair_calls] == [
        str(start_ms),
        str(start_ms + (1000 * duration_ms)),
    ]


def test_adapter_rest_page_binds_terminal_response_after_retry(
    tmp_path: Path,
) -> None:
    provider = _module()
    start_ms = 1_735_689_600_000
    duration_ms = 300_000

    def archive_request(url: str) -> object:
        return provider.RawHttpResponse(url, 404, {}, b"")

    calls = 0

    def rest_request(url: str, _params: dict[str, str]) -> object:
        nonlocal calls
        calls += 1
        if calls == 1:
            return provider.RawHttpResponse(url, 429, {}, b'{"code":-1003}')
        rows = [
            [
                start_ms,
                "100",
                "102",
                "99",
                "101",
                "3",
                start_ms + duration_ms - 1,
                "0",
                1,
                "0",
                "0",
                "0",
            ]
        ]
        return provider.RawHttpResponse(
            url,
            200,
            {},
            json.dumps(rows, separators=(",", ":")).encode(),
        )

    adapter = _adapter(
        archive_request,
        rest_request,
        retry_policy=provider.RetryPolicy(2, 0, 1),
    )
    start_ns = start_ms * 1_000_000
    result = _fetch(
        adapter,
        _plan(
            adapter,
            _window(start_ns=start_ns, end_ns=start_ns + 300_000_000_000),
        ),
        _policy(tmp_path),
    )

    repair = next(
        artifact
        for artifact in result.artifacts
        if isinstance(artifact, provider.StoredRestRepairArtifact)
    )
    assert [response.status for response in repair.responses] == [429, 200]
    assert repair.pages[0].response.status == 200
    assert repair.pages[0].response.request_sequence == 2


def test_binance_fetch_uses_the_publication_session_artifact_capability(
    tmp_path: Path,
) -> None:
    provider = _module()
    acquisition = importlib.import_module("ntv4.validation.acquisition")
    publication = importlib.import_module("ntv4.validation.publication")
    start_ms = 1_735_689_600_000
    duration_ms = 300_000
    start_ns = start_ms * 1_000_000
    window = _window(
        start_ns=start_ns,
        end_ns=start_ns + (duration_ms * 1_000_000),
    )

    def archive_request(url: str) -> object:
        return provider.RawHttpResponse(url, 404, {}, b"")

    def rest_request(url: str, _params: dict[str, str]) -> object:
        rows = [
            [
                start_ms,
                "100",
                "102",
                "99",
                "101",
                "3",
                start_ms + duration_ms - 1,
                "0",
                1,
                "0",
                "0",
                "0",
            ]
        ]
        return provider.RawHttpResponse(
            url,
            200,
            {"Content-Type": "application/json"},
            json.dumps(rows, separators=(",", ":")).encode(),
        )

    adapter = _adapter(archive_request, rest_request)
    plan = _plan(adapter, window)
    request_lock = publication.create_request_lock(
        {
            "schema_version": "nt-v4-validation-request-lock/v1",
            "strategy_adapter_id": "portable_strategy/v1",
            "provider_adapter_id": provider.BINANCE_ADAPTER_ID,
            "source_binding_id": "sealed-source/v1",
            "data_requirements_id": "d" * 64,
            "resolved_window": window.to_dict(),
            "settle_policy": {
                "end_policy": "last_fully_closed_bar",
                "settle_buffer_seconds": 0,
            },
            "acquisition_policy_ref": provider.BINANCE_ACQUISITION_POLICY_REF,
            "normalization_schema_version": ("nt-v4-validation-normalized-bar/v1"),
        }
    )
    publisher = publication.GenerationPublisher(tmp_path / "publication")

    def artifact_references(value: object) -> list[object]:
        if type(value) is acquisition.StoredArtifactReference:
            return [value]
        if type(value) is tuple:
            references: list[object] = []
            for item in value:
                references.extend(artifact_references(item))
            return references
        if is_dataclass(value):
            references = []
            for item in fields(value):
                references.extend(artifact_references(getattr(value, item.name)))
            return references
        return []

    with publisher.begin(request_lock, run_id="real-acquisition-store") as session:
        with session.open_artifact_store() as store:
            result = adapter.fetch(
                plan,
                acquisition.AcquisitionStoragePolicy(
                    generation_root=store.root,
                    acquisition_policy_ref=provider.BINANCE_ACQUISITION_POLICY_REF,
                    minimum_free_after_bytes=25_000_000_000,
                ),
                artifact_store=store,
            )
            references = {
                id(reference): reference
                for reference in artifact_references(result.artifacts)
            }
            assert references
            assert {reference.capability for reference in references.values()} == {
                "raw",
                "rest",
            }
            for reference in references.values():
                assert store.owns_reference(reference)
                assert session.bind_artifact_reference(reference) == {
                    "path": reference.relative_path,
                    "sha256": reference.sha256,
                    "size_bytes": reference.size_bytes,
                }

            source = next(iter(references.values()))
            forged = acquisition.StoredArtifactReference(
                capability=source.capability,
                relative_path=source.relative_path,
                sha256=source.sha256,
                size_bytes=source.size_bytes,
            )
            with pytest.raises(
                publication.PublicationIntegrityError,
                match="foreign|staging|capability|artifact",
            ):
                session.bind_artifact_reference(forged)
            result.candidates.close()


def test_rest_decoder_preserves_original_per_page_source_row_number() -> None:
    provider = _module()
    start_ms = 1_735_689_600_000
    duration_ms = 300_000
    rows = tuple(
        tuple(
            [
                start_ms + (index * duration_ms),
                "100",
                "102",
                "99",
                "101",
                "3",
                start_ms + ((index + 1) * duration_ms) - 1,
                "0",
                1,
                "0",
                "0",
                "0",
            ]
        )
        for index in range(2)
    )
    body = json.dumps(rows, separators=(",", ":")).encode()
    retained = provider.RetainedHttpResponse(
        request_url=provider.BINANCE_SPOT_KLINES,
        query_parameters=(),
        request_sequence=1,
        final_url=provider.BINANCE_SPOT_KLINES,
        status=200,
        content_type="application/json",
        date=None,
        etag=None,
        body=body,
        body_sha256=__import__("hashlib").sha256(body).hexdigest(),
    )
    result = provider.RestRangeResult(
        status=provider.RestPageStatus.SUCCESS,
        outcome=OutcomeCode.SUCCESS,
        rows=rows,
        responses=(retained,),
        errors=(),
        pages=(
            provider.RestPageEvidence(
                request_sequence=1,
                row_count=2,
                first_open_ms=str(start_ms),
                last_open_ms=str(start_ms + duration_ms),
                response=retained,
            ),
        ),
    )
    adapter = _adapter(
        lambda _url: pytest.fail("decoder fetched archive data"),
        lambda _url, _params: pytest.fail("decoder fetched REST data"),
    )
    start_ns = start_ms * 1_000_000
    duration_ns = duration_ms * 1_000_000
    plan = _plan(
        adapter,
        _window(start_ns=start_ns, end_ns=start_ns + (2 * duration_ns)),
    )
    artifact = provider.RestRepairArtifact(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time_ms=str(start_ms),
        end_time_ms=str(start_ms + (2 * duration_ms)),
        result=result,
    )

    decoded = adapter._decode_rest(
        plan,
        plan.items[0],
        artifact,
        {start_ns + duration_ns},
    )

    assert len(decoded) == 1
    assert decoded[0].source_row_number == 2


def test_rest_decoder_validates_misaligned_rows_before_missing_slot_filter() -> None:
    provider = _module()
    start_ms = 1_735_689_600_001
    duration_ms = 300_000
    row = (
        start_ms,
        "100",
        "102",
        "99",
        "101",
        "3",
        start_ms + duration_ms - 1,
        "0",
        1,
        "0",
        "0",
        "0",
    )
    body = json.dumps([row], separators=(",", ":")).encode()
    retained = provider.RetainedHttpResponse(
        request_url=provider.BINANCE_SPOT_KLINES,
        query_parameters=(),
        request_sequence=1,
        final_url=provider.BINANCE_SPOT_KLINES,
        status=200,
        content_type="application/json",
        date=None,
        etag=None,
        body=body,
        body_sha256=__import__("hashlib").sha256(body).hexdigest(),
    )
    result = provider.RestRangeResult(
        status=provider.RestPageStatus.SUCCESS,
        outcome=OutcomeCode.SUCCESS,
        rows=(row,),
        responses=(retained,),
        errors=(),
        pages=(
            provider.RestPageEvidence(
                request_sequence=1,
                row_count=1,
                first_open_ms=str(start_ms),
                last_open_ms=str(start_ms),
                response=retained,
            ),
        ),
    )
    adapter = _adapter(
        lambda _url: pytest.fail("decoder fetched archive data"),
        lambda _url, _params: pytest.fail("decoder fetched REST data"),
    )
    aligned_start_ns = 1_735_689_600_000_000_000
    plan = _plan(
        adapter,
        _window(
            start_ns=aligned_start_ns,
            end_ns=aligned_start_ns + 300_000_000_000,
        ),
    )
    artifact = provider.RestRepairArtifact(
        provider_symbol="BTCUSDT",
        provider_interval="5m",
        start_time_ms=str(start_ms),
        end_time_ms=str(start_ms + duration_ms),
        result=result,
    )

    with pytest.raises(ValueError, match="align|interval|timestamp|REST"):
        adapter._decode_rest(plan, plan.items[0], artifact, lambda _opened: False)


def test_malformed_checksum_is_retried_and_rejected_before_any_zip_request(
    tmp_path: Path,
) -> None:
    provider = _module()
    checksum_calls = 0
    zip_calls = 0
    rest_calls = 0

    def archive_request(url: str) -> object:
        nonlocal checksum_calls, zip_calls
        if url.endswith(".CHECKSUM"):
            checksum_calls += 1
            return provider.RawHttpResponse(url, 200, {}, b"not-a-checksum\n")
        zip_calls += 1
        return provider.RawHttpResponse(url, 404, {}, b"")

    def rest_request(url: str, _params: dict[str, str]) -> object:
        nonlocal rest_calls
        rest_calls += 1
        return provider.RawHttpResponse(url, 200, {}, b"[]")

    adapter = _adapter(
        archive_request,
        rest_request,
        retry_policy=provider.RetryPolicy(2, 0, 1),
    )
    start = 1_735_689_600_000_000_000
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )

    assert result.child_outcomes[0].outcome is OutcomeCode.SOURCE_ARTIFACT_MISMATCH
    assert checksum_calls == 2
    assert zip_calls == 0
    assert rest_calls == 0


def test_adapter_snapshots_exchange_info_response_before_external_mutation() -> None:
    provider = _module()
    original = (FIXTURES / "exchange-info.json").read_bytes()
    response = provider.RawHttpResponse(
        final_url=provider.BINANCE_SPOT_INFO,
        status=200,
        headers={"Content-Type": "application/json"},
        body=original,
    )
    adapter = provider.BinanceSpotPublicAdapter(
        exchange_info_response=response,
        archive_request=lambda _url: pytest.fail("planning fetched an archive"),
        rest_request=lambda _url, _params: pytest.fail("planning fetched REST"),
        sleep=lambda _seconds: None,
    )
    object.__setattr__(response, "body", b'{"symbols":[]}')
    object.__setattr__(response, "status", 503)

    plan = _plan(
        adapter,
        _window(
            start_ns=1_735_689_600_000_000_000,
            end_ns=1_735_689_900_000_000_000,
        ),
    )

    assert plan.items[0].provider_symbol == "BTCUSDT"
    assert plan.exchange_info_body == original
    exchange_artifact = adapter._exchange_artifact
    assert exchange_artifact.response.body == original
    assert exchange_artifact.response.status == 200


def test_binance_adapter_rejects_any_nonreviewed_acquisition_policy() -> None:
    adapter = _adapter(
        lambda _url: pytest.fail("invalid policy fetched an archive"),
        lambda _url, _params: pytest.fail("invalid policy fetched REST"),
    )
    start = 1_735_689_600_000_000_000

    with pytest.raises(ValueError, match="policy|supported|reviewed"):
        _plan(
            adapter,
            _window(start_ns=start, end_ns=start + 300_000_000_000),
            policy_ref="other-reviewed-policy/v1",
        )


def _candidate(
    *,
    source_open_ns: int,
    close: str = "101",
    artifact: str,
) -> object:
    normalization = importlib.import_module("ntv4.validation.normalization")
    duration = 300_000_000_000
    return normalization.ProviderBarCandidate(
        data_requirements_id="d" * 64,
        provider_adapter_id="binance_spot_public/v1",
        instrument_id="BTCUSDT.BINANCE",
        venue="BINANCE",
        market_type="spot",
        bar_interval_ns=str(duration),
        source_open_ns=str(source_open_ns),
        source_close_inclusive_ns=str(source_open_ns + duration - 1_000),
        source_unit_ns="1000",
        open="100",
        high="102",
        low="99",
        close=close,
        volume="3",
        source_artifact_id=artifact,
        source_row_number=1,
    )


def test_archive_reconciliation_compares_all_fetched_overlaps_before_gap_selection() -> (
    None
):
    provider = _module()
    opened = 1_735_689_600_000_000_000
    monthly = (_candidate(source_open_ns=opened, artifact="archive:monthly"),)
    daily = (
        _candidate(source_open_ns=opened, artifact="archive:daily"),
        _candidate(
            source_open_ns=opened + 300_000_000_000,
            artifact="archive:daily",
        ),
    )

    reconciled = provider.reconcile_archive_candidates(monthly, daily)

    assert tuple(item.source_open_ns for item in reconciled.candidates) == (
        str(opened),
        str(opened + 300_000_000_000),
    )
    assert reconciled.identical_overlaps == (
        provider.IdenticalArchiveOverlap(
            instrument_id="BTCUSDT.BINANCE",
            bar_interval_ns="300000000000",
            source_open_ns=str(opened),
            source_artifact_ids=("archive:monthly", "archive:daily"),
        ),
    )

    conflicting = (
        _candidate(
            source_open_ns=opened,
            close="101.5",
            artifact="archive:daily-conflict",
        ),
    )
    with pytest.raises(ValueError, match="conflict|overlap|duplicate"):
        provider.reconcile_archive_candidates(monthly, conflicting)


def test_whole_archive_absence_requires_both_404s_before_rest_fallback(
    tmp_path: Path,
) -> None:
    provider = _module()
    archive_calls: list[str] = []
    rest_calls: list[tuple[str, dict[str, str]]] = []
    opened_ms = 1_735_689_600_000
    closed_ms = opened_ms + 300_000 - 1
    rest_body = json.dumps(
        [[opened_ms, "100", "102", "99", "101", "3", closed_ms]]
    ).encode()

    def archive_request(url: str) -> object:
        archive_calls.append(url)
        return provider.RawHttpResponse(url, 404, {}, b"")

    def rest_request(url: str, params: dict[str, str]) -> object:
        rest_calls.append((url, dict(params)))
        return provider.RawHttpResponse(url, 200, {}, rest_body)

    adapter = _adapter(archive_request, rest_request)
    start = opened_ms * 1_000_000
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )

    assert result.child_outcomes[0].outcome is OutcomeCode.SUCCESS
    assert [url.endswith(".CHECKSUM") for url in archive_calls] == [True, False]
    assert len(rest_calls) == 1


def test_checksum_404_with_present_zip_is_fatal_and_never_repairs(
    tmp_path: Path,
) -> None:
    provider = _module()
    archive_calls: list[str] = []
    rest_calls: list[object] = []

    def archive_request(url: str) -> object:
        archive_calls.append(url)
        return provider.RawHttpResponse(
            url,
            404 if url.endswith(".CHECKSUM") else 200,
            {},
            b"" if url.endswith(".CHECKSUM") else _valid_zip(),
        )

    adapter = _adapter(
        archive_request,
        lambda url, params: rest_calls.append((url, params)),
        retry_policy=provider.RetryPolicy(1, 0, 1),
    )
    start = 1_735_689_600_000_000_000
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )

    assert result.child_outcomes[0].outcome is OutcomeCode.SOURCE_ARTIFACT_MISMATCH
    assert [url.endswith(".CHECKSUM") for url in archive_calls] == [True, False]
    assert rest_calls == []


def test_checksum_404_with_retryable_zip_status_retries_before_absence_fallback(
    tmp_path: Path,
) -> None:
    provider = _module()
    archive_calls: list[str] = []
    zip_attempts = 0
    opened_ms = 1_735_689_600_000
    closed_ms = opened_ms + 300_000 - 1

    def archive_request(url: str) -> object:
        nonlocal zip_attempts
        archive_calls.append(url)
        if url.endswith(".CHECKSUM"):
            return provider.RawHttpResponse(url, 404, {}, b"")
        zip_attempts += 1
        return provider.RawHttpResponse(
            url,
            503 if zip_attempts == 1 else 404,
            {},
            b"",
        )

    adapter = _adapter(
        archive_request,
        lambda url, _params: provider.RawHttpResponse(
            url,
            200,
            {},
            json.dumps(
                [[opened_ms, "100", "102", "99", "101", "3", closed_ms]]
            ).encode(),
        ),
        retry_policy=provider.RetryPolicy(2, 0, 1),
    )
    start = opened_ms * 1_000_000
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )

    assert result.child_outcomes[0].outcome is OutcomeCode.SUCCESS
    assert [url.endswith(".CHECKSUM") for url in archive_calls] == [
        True,
        False,
        True,
        False,
    ]


@pytest.mark.parametrize(
    "csv_body",
    (
        b"",
        b"1735776000000000,100,102,99,101,3,1735776299999999,0,1,0,0,0\n",
    ),
)
def test_checksum_valid_empty_or_out_of_period_archive_is_validation_failure(
    tmp_path: Path,
    csv_body: bytes,
) -> None:
    provider = _module()
    name = "BTCUSDT-5m-2025-01-01.csv"
    archive_body = _zip_with_members((name, csv_body, stat.S_IFREG | 0o644))
    digest = __import__("hashlib").sha256(archive_body).hexdigest()
    rest_calls: list[object] = []

    def archive_request(url: str) -> object:
        basename = url.removesuffix(".CHECKSUM").rsplit("/", 1)[-1]
        body = (
            f"{digest}  {basename}\n".encode()
            if url.endswith(".CHECKSUM")
            else archive_body
        )
        return provider.RawHttpResponse(url, 200, {}, body)

    adapter = _adapter(
        archive_request,
        lambda url, params: rest_calls.append((url, params)),
        retry_policy=provider.RetryPolicy(1, 0, 1),
    )
    start = 1_735_689_600_000_000_000
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )

    assert result.child_outcomes[0].outcome is OutcomeCode.DATA_VALIDATION_FAILURE
    assert rest_calls == []


@pytest.mark.parametrize(
    ("member_bytes", "expected_rows"),
    (
        (b"one\ntwo\n", 2),
        (b"one\r\ntwo\r\n", 2),
        (b"one\rtwo\r", 2),
        (b"one\r\ntwo\rthree\n", 3),
        ((b"x" * 65_535) + b"\r\ntwo\r\n", 2),
    ),
)
def test_archive_row_limit_counts_logical_records_for_all_newline_forms(
    member_bytes: bytes,
    expected_rows: int,
) -> None:
    provider = _module()
    name = "BTCUSDT-5m-2026-01-01.csv"
    archive = _zip_with_members((name, member_bytes, stat.S_IFREG | 0o644))
    checksum = (
        f"{__import__('hashlib').sha256(archive).hexdigest()}  "
        "BTCUSDT-5m-2026-01-01.zip\n"
    ).encode()
    limits = provider.ArchiveResourceLimits(
        maximum_compressed_bytes=len(archive) + 1,
        maximum_uncompressed_bytes=len(member_bytes) + 1,
        maximum_compression_ratio=max(len(member_bytes), 1),
        maximum_rows=expected_rows,
    )

    verified = provider.verify_and_extract_archive(
        archive,
        checksum,
        zip_basename="BTCUSDT-5m-2026-01-01.zip",
        expected_csv_member=name,
        resource_limits=limits,
    )
    assert verified.row_count == expected_rows

    with pytest.raises(ValueError, match="row|record|limit"):
        provider.verify_and_extract_archive(
            archive,
            checksum,
            zip_basename="BTCUSDT-5m-2026-01-01.zip",
            expected_csv_member=name,
            resource_limits=provider.ArchiveResourceLimits(
                maximum_compressed_bytes=len(archive) + 1,
                maximum_uncompressed_bytes=len(member_bytes) + 1,
                maximum_compression_ratio=max(len(member_bytes), 1),
                maximum_rows=expected_rows - 1,
            ),
        )


def test_binance_adapter_snapshots_retry_policy_before_callbacks(
    tmp_path: Path,
) -> None:
    provider = _module()
    retry_policy = provider.RetryPolicy(1, 0, 1)
    calls = 0

    def archive_request(url: str) -> object:
        nonlocal calls
        calls += 1
        return provider.RawHttpResponse(url, 200, {}, b"malformed\n")

    adapter = _adapter(
        archive_request,
        lambda _url, _params: pytest.fail("integrity failure used REST"),
        retry_policy=retry_policy,
    )
    object.__setattr__(retry_policy, "maximum_attempts", 5)
    start = 1_735_689_600_000_000_000
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )

    assert result.child_outcomes[0].outcome is OutcomeCode.SOURCE_ARTIFACT_MISMATCH
    assert calls == 1


def test_binance_plan_exposes_all_zip_head_targets_before_any_get() -> None:
    get_calls: list[str] = []
    adapter = _adapter(
        lambda url: get_calls.append(url),
        lambda _url, _params: pytest.fail("preflight handoff used REST"),
    )
    start = 1_735_689_600_000_000_000
    plan = _plan(
        adapter,
        _window(start_ns=start, end_ns=start + 300_000_000_000),
    )

    targets = adapter.preflight_targets(plan)

    assert get_calls == []
    assert tuple(target.artifact_id for target in targets) == (
        "archive:BTCUSDT:5m:daily:2025-01-01",
    )
    assert tuple(target.canonical_url for target in targets) == (
        plan.items[0].archive_requests[0].zip_url,
    )


def test_evidence_preflight_selects_complete_monthly_pair_without_probing_daily(
    tmp_path: Path,
) -> None:
    provider = _module()
    probes: list[str] = []

    def probe(url: str) -> object:
        probes.append(url)
        if "/daily/" in url:
            pytest.fail("selected monthly pair must exclude daily alternatives")
        return provider.ArchivePreflightProbe(
            status=200,
            content_length=100 if url.endswith(".CHECKSUM") else 1_000,
        )

    adapter = _adapter(
        lambda _url: pytest.fail("preflight performed GET"),
        lambda _url, _params: pytest.fail("preflight performed REST GET"),
        archive_preflight_probe=probe,
        current_free_bytes=lambda _root: 100_000_000_000,
    )
    start = 1_735_689_600_000_000_000  # 2025-01-01T00:00:00Z
    end = 1_738_368_000_000_000_000  # 2025-02-01T00:00:00Z
    plan = _plan(adapter, _window(start_ns=start, end_ns=end))
    with StagingArtifactStore(tmp_path) as store:
        result = adapter.preflight_v2(
            plan,
            _policy(tmp_path),
            artifact_store=store,
            profile=_storage_profile(),
            expected_actor_evaluations=(end - start) // 300_000_000_000,
            simulation_requirements_id="f" * 64,
        )

    assert result.exact_source_bytes == 1_100
    assert len(result.selected_sources) == 2
    assert probes == [
        plan.items[0].archive_requests[0].zip_url,
        plan.items[0].archive_requests[0].checksum_url,
    ]
    selected = tuple(
        item
        for item in result.archive_selection_trace
        if item.disposition is provider.ArchiveProbeDisposition.SELECTED
    )
    excluded = tuple(
        item
        for item in result.archive_selection_trace
        if item.disposition is provider.ArchiveProbeDisposition.EXCLUDED
    )
    assert len(selected) == 2
    assert len(excluded) == 62
    assert all(item.status is None for item in excluded)
    assert all(
        item.reason is provider.ArchiveProbeReason.MONTHLY_PAIR_SELECTED
        for item in result.archive_selection_trace
    )


def test_reviewed_adapter_preflight_routes_to_v2_while_legacy_api_remains(
    tmp_path: Path,
) -> None:
    provider = _module()

    def probe(url: str) -> object:
        return provider.ArchivePreflightProbe(
            status=200,
            content_length=10 if url.endswith(".CHECKSUM") else 1_000,
        )

    adapter = _adapter(
        lambda _url: pytest.fail("preflight performed GET"),
        lambda _url, _params: pytest.fail("preflight performed REST GET"),
        archive_preflight_probe=probe,
        storage_observation_profile=_storage_profile(),
        expected_actor_evaluations=lambda _plan: 1,
        simulation_requirements_id="f" * 64,
    )
    start = 1_735_689_600_000_000_000
    plan = _plan(
        adapter,
        _window(start_ns=start, end_ns=start + 300_000_000_000),
    )
    with StagingArtifactStore(tmp_path) as store:
        result = adapter.preflight(
            plan,
            _policy(tmp_path),
            artifact_store=store,
        )

    assert type(result) is provider.BinanceEvidenceBasedDiskPreflightResult
    assert result.exact_source_bytes == 1_010
    assert result.expected_actor_evaluations == 1


def test_reviewed_evaluation_callback_cannot_mutate_preflight_inputs(
    tmp_path: Path,
) -> None:
    provider = _module()
    policy = _policy(tmp_path)

    def probe(url: str) -> object:
        return provider.ArchivePreflightProbe(
            status=200,
            content_length=10 if url.endswith(".CHECKSUM") else 1_000,
        )

    def evaluations(callback_plan: object) -> int:
        object.__setattr__(callback_plan, "data_requirements_id", "a" * 64)
        object.__setattr__(
            policy,
            "minimum_free_after_bytes",
            25_000_000_001,
        )
        return 1

    adapter = _adapter(
        lambda _url: pytest.fail("preflight performed GET"),
        lambda _url, _params: pytest.fail("preflight performed REST GET"),
        archive_preflight_probe=probe,
        storage_observation_profile=_storage_profile(),
        expected_actor_evaluations=evaluations,
        simulation_requirements_id="f" * 64,
    )
    start = 1_735_689_600_000_000_000
    plan = _plan(
        adapter,
        _window(start_ns=start, end_ns=start + 300_000_000_000),
    )
    with StagingArtifactStore(tmp_path) as store:
        result = adapter.preflight(
            plan,
            policy,
            artifact_store=store,
        )

    assert result.data_requirements_id == plan.data_requirements_id
    assert result.minimum_free_after_bytes == 25_000_000_000


def test_evidence_preflight_monthly_404_selects_only_necessary_daily_pairs(
    tmp_path: Path,
) -> None:
    provider = _module()
    probes: list[str] = []

    def probe(url: str) -> object:
        probes.append(url)
        if "/monthly/" in url:
            return provider.ArchivePreflightProbe(status=404, content_length=None)
        return provider.ArchivePreflightProbe(
            status=200,
            content_length=10 if url.endswith(".CHECKSUM") else 1_000,
        )

    adapter = _adapter(
        lambda _url: pytest.fail("preflight performed GET"),
        lambda _url, _params: pytest.fail("preflight performed REST GET"),
        archive_preflight_probe=probe,
        current_free_bytes=lambda _root: 100_000_000_000,
    )
    start = 1_735_689_600_000_000_000
    end = 1_738_368_000_000_000_000
    plan = _plan(adapter, _window(start_ns=start, end_ns=end))
    with StagingArtifactStore(tmp_path) as store:
        result = adapter.preflight_v2(
            plan,
            _policy(tmp_path),
            artifact_store=store,
            profile=_storage_profile(),
            expected_actor_evaluations=(end - start) // 300_000_000_000,
            simulation_requirements_id="f" * 64,
        )

    assert len(probes) == 64
    assert len(result.selected_sources) == 62
    assert result.exact_source_bytes == 31 * (1_000 + 10)
    assert all("/daily/" in item.canonical_url for item in result.selected_sources)
    monthly = result.archive_selection_trace[:2]
    assert all(item.status == 404 for item in monthly)
    assert all(
        item.reason is provider.ArchiveProbeReason.MONTHLY_PAIR_NOT_FOUND
        for item in monthly
    )
    assert all(
        item.reason is provider.ArchiveProbeReason.DAILY_FALLBACK_SELECTED
        for item in result.archive_selection_trace[2:]
    )


def test_evidence_preflight_retry_budget_never_multiplies_retained_source_bytes(
    tmp_path: Path,
) -> None:
    provider = _module()
    start = 1_735_689_600_000_000_000
    end = start + 300_000_000_000
    results: list[object] = []
    probe_counts: list[int] = []

    for attempts in (1, 7):
        calls = 0

        def probe(url: str) -> object:
            nonlocal calls
            calls += 1
            return provider.ArchivePreflightProbe(
                status=200,
                content_length=10 if url.endswith(".CHECKSUM") else 1_000,
            )

        adapter = _adapter(
            lambda _url: pytest.fail("preflight performed GET"),
            lambda _url, _params: pytest.fail("preflight performed REST GET"),
            retry_policy=provider.RetryPolicy(attempts, 0, 1),
            archive_preflight_probe=probe,
            current_free_bytes=lambda _root: 100_000_000_000,
        )
        root = tmp_path / f"attempts-{attempts}"
        root.mkdir()
        plan = _plan(adapter, _window(start_ns=start, end_ns=end))
        with StagingArtifactStore(root) as store:
            results.append(
                adapter.preflight_v2(
                    plan,
                    _policy(root),
                    artifact_store=store,
                    profile=_storage_profile(),
                    expected_actor_evaluations=1,
                    simulation_requirements_id="f" * 64,
                )
            )
        probe_counts.append(calls)

    assert probe_counts == [2, 2]
    assert [result.exact_source_bytes for result in results] == [1_010, 1_010]
    assert results[0].working_bytes == results[1].working_bytes


@pytest.mark.parametrize(
    ("status", "content_length"),
    (
        (500, None),
        (200, None),
        (200, 0),
        (200, -1),
        (200, True),
        (200, "10"),
        (404, 1),
    ),
)
def test_archive_preflight_probe_rejects_unknown_or_unusable_measurements(
    status: object,
    content_length: object,
) -> None:
    provider = _module()

    with pytest.raises(
        (TypeError, ValueError, provider.UnknownContentLengthError),
        match="status|length|positive|absent|unknown",
    ):
        provider.ArchivePreflightProbe(  # type: ignore[arg-type]
            status=status,
            content_length=content_length,
        )


@pytest.mark.parametrize(
    ("zip_status", "checksum_status", "message"),
    (
        (200, 404, "disagree"),
        (404, 200, "disagree"),
        (404, 404, "unresolved"),
    ),
)
def test_evidence_preflight_rejects_incomplete_or_unresolved_daily_pair(
    tmp_path: Path,
    zip_status: int,
    checksum_status: int,
    message: str,
) -> None:
    provider = _module()

    def probe(url: str) -> object:
        status = checksum_status if url.endswith(".CHECKSUM") else zip_status
        return provider.ArchivePreflightProbe(
            status=status,
            content_length=100 if status == 200 else None,
        )

    adapter = _adapter(
        lambda _url: pytest.fail("preflight performed GET"),
        lambda _url, _params: pytest.fail("preflight performed REST GET"),
        archive_preflight_probe=probe,
    )
    start = 1_735_689_600_000_000_000
    plan = _plan(
        adapter,
        _window(start_ns=start, end_ns=start + 300_000_000_000),
    )
    with StagingArtifactStore(tmp_path) as store:
        with pytest.raises(provider.ArchiveSelectionError, match=message) as error:
            adapter.preflight_v2(
                plan,
                _policy(tmp_path),
                artifact_store=store,
                profile=_storage_profile(),
                expected_actor_evaluations=1,
                simulation_requirements_id="f" * 64,
            )

    assert len(error.value.trace) == 2
    assert all(
        item.disposition is provider.ArchiveProbeDisposition.EXCLUDED
        for item in error.value.trace
    )


def test_evidence_preflight_rejects_duplicate_plan_selection_before_probe(
    tmp_path: Path,
) -> None:
    provider = _module()
    calls = 0

    def probe(_url: str) -> object:
        nonlocal calls
        calls += 1
        return provider.ArchivePreflightProbe(status=200, content_length=100)

    adapter = _adapter(
        lambda _url: pytest.fail("preflight performed GET"),
        lambda _url, _params: pytest.fail("preflight performed REST GET"),
        archive_preflight_probe=probe,
    )
    start = 1_735_689_600_000_000_000
    plan = _plan(
        adapter,
        _window(start_ns=start, end_ns=start + 300_000_000_000),
    )
    requests = plan.items[0].archive_requests
    object.__setattr__(plan.items[0], "archive_requests", requests + (requests[0],))

    with StagingArtifactStore(tmp_path) as store:
        with pytest.raises(provider.ArchiveSelectionError, match="duplicate"):
            adapter.preflight_v2(
                plan,
                _policy(tmp_path),
                artifact_store=store,
                profile=_storage_profile(),
                expected_actor_evaluations=1,
                simulation_requirements_id="f" * 64,
            )

    assert calls == 0


@pytest.mark.parametrize("oversized_resource", ("zip", "checksum"))
def test_evidence_preflight_keeps_individual_response_caps_as_rejections(
    tmp_path: Path,
    oversized_resource: str,
) -> None:
    provider = _module()
    limits = provider.ArchiveResourceLimits(
        maximum_compressed_bytes=1_000,
        maximum_uncompressed_bytes=10_000,
        maximum_compression_ratio=100,
        maximum_rows=1_000,
    )

    def probe(url: str) -> object:
        checksum = url.endswith(".CHECKSUM")
        if oversized_resource == "checksum" and checksum:
            length = provider.MAX_CHECKSUM_RESPONSE_BYTES + 1
        elif oversized_resource == "zip" and not checksum:
            length = limits.maximum_compressed_bytes + 1
        else:
            length = 100
        return provider.ArchivePreflightProbe(status=200, content_length=length)

    adapter = _adapter(
        lambda _url: pytest.fail("preflight performed GET"),
        lambda _url, _params: pytest.fail("preflight performed REST GET"),
        archive_preflight_probe=probe,
        archive_resource_limits=limits,
    )
    start = 1_735_689_600_000_000_000
    plan = _plan(
        adapter,
        _window(start_ns=start, end_ns=start + 300_000_000_000),
    )
    with StagingArtifactStore(tmp_path) as store:
        with pytest.raises(provider.ArchiveSelectionError, match="cap"):
            adapter.preflight_v2(
                plan,
                _policy(tmp_path),
                artifact_store=store,
                profile=_storage_profile(),
                expected_actor_evaluations=1,
                simulation_requirements_id="f" * 64,
            )


def test_preflight_uses_actual_archive_ratio_and_names_every_working_component(
    tmp_path: Path,
) -> None:
    provider = _module()
    adapter = _adapter(
        lambda _url: pytest.fail("preflight performed GET"),
        lambda _url, _params: pytest.fail("preflight performed REST GET"),
        archive_resource_limits=provider.ArchiveResourceLimits(
            maximum_compressed_bytes=10_000,
            maximum_uncompressed_bytes=100_000,
            maximum_compression_ratio=50,
            maximum_rows=1_000,
        ),
        head_content_length=lambda _url: 1_000,
        current_free_bytes=lambda _root: 100_000_000_000,
    )
    start = 1_735_689_600_000_000_000
    with StagingArtifactStore(tmp_path) as store:
        estimate = adapter.preflight(
            _plan(
                adapter,
                _window(start_ns=start, end_ns=start + 300_000_000_000),
            ),
            _policy(tmp_path),
            artifact_store=store,
        )

    assert estimate is not None
    assert estimate.remote_source_bytes > 1_000
    assert estimate.expanded_working_bytes >= 50_000
    assert set(estimate.component_bytes) == {
        "archive_zip",
        "archive_checksum",
        "archive_member",
        "rest_responses",
        "candidate_spool",
        "sqlite_state",
        "catalog",
        "receipt_inventory",
    }
    assert all(value > 0 for value in estimate.component_bytes.values())
    assert estimate.simultaneous_peak_bytes >= sum(estimate.component_bytes.values())


def test_preflight_constants_cover_every_enforced_rest_and_candidate_ceiling(
    tmp_path: Path,
) -> None:
    provider = _module()
    acquisition = importlib.import_module("ntv4.validation.acquisition")
    adapter = _adapter(
        lambda _url: pytest.fail("preflight performed GET"),
        lambda _url, _params: pytest.fail("preflight performed REST GET"),
        head_content_length=lambda _url: 1_000,
        current_free_bytes=lambda _root: 100_000_000_000,
    )
    start = 1_735_689_600_000_000_000
    plan = _plan(
        adapter,
        _window(start_ns=start, end_ns=start + 300_000_000_000),
    )
    with StagingArtifactStore(tmp_path) as store:
        estimate = adapter.preflight(
            plan,
            _policy(tmp_path),
            artifact_store=store,
        )

    assert estimate is not None
    expected_rows = 1
    expected_pages = 1
    assert (
        estimate.component_bytes["rest_responses"]
        >= expected_pages * provider.MAX_REST_RESPONSE_BYTES
    )
    assert estimate.component_bytes["candidate_spool"] >= (
        expected_rows * (8 + acquisition.MAX_CANDIDATE_RECORD_BYTES)
        + acquisition.CANDIDATE_SPOOL_OVERHEAD_BYTES
    )


@pytest.fixture(scope="module")
def p1y_156_stream_preflight(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[ModuleType, ModuleType, object, int, int]:
    provider = _module()
    acquisition = importlib.import_module("ntv4.validation.acquisition")
    selectors: list[ProviderSelectorView] = []
    streams: list[ProviderStreamView] = []
    symbols: list[dict[str, object]] = []
    for index in range(156):
        base_asset = f"A{index:03d}"
        provider_symbol = f"{base_asset}USDT"
        instrument_key = f"asset-{index:03d}"
        selectors.append(
            ProviderSelectorView(
                instrument_key=instrument_key,
                roles=("universe",),
                selector_schema_version=provider.BINANCE_SELECTOR_SCHEMA,
                selector_payload_sha256="e" * 64,
                selector_payload={
                    "base_asset": base_asset,
                    "quote_asset": "USDT",
                },
            )
        )
        streams.append(
            ProviderStreamView(
                stream_id=f"bars-{index:03d}",
                instrument_key=instrument_key,
                data_kind="bar",
                duration_ns="300000000000",
                price_type="last",
                aggregation_type="external",
                required_provider_capability_id=(
                    provider.BINANCE_FIVE_MINUTE_CAPABILITY_ID
                ),
            )
        )
        symbols.append(
            {
                "symbol": provider_symbol,
                "status": "TRADING",
                "baseAsset": base_asset,
                "baseAssetPrecision": 8,
                "quoteAsset": "USDT",
                "quotePrecision": 8,
                "quoteAssetPrecision": 8,
                "isSpotTradingAllowed": True,
                "filters": [],
            }
        )
    exchange_info = json.dumps(
        {
            "timezone": "UTC",
            "serverTime": 1_735_689_600_000,
            "rateLimits": [],
            "exchangeFilters": [],
            "symbols": symbols,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    limits = provider.ArchiveResourceLimits(
        maximum_compressed_bytes=4_096,
        maximum_uncompressed_bytes=32_768,
        maximum_compression_ratio=50,
        maximum_rows=2_000_000,
    )
    adapter = provider.BinanceSpotPublicAdapter(
        exchange_info_response=provider.RawHttpResponse(
            final_url=provider.BINANCE_SPOT_INFO,
            status=200,
            headers={"Content-Type": "application/json"},
            body=exchange_info,
        ),
        archive_request=lambda _url: pytest.fail("preflight performed GET"),
        rest_request=lambda _url, _params: pytest.fail("preflight performed REST GET"),
        sleep=lambda _seconds: None,
        archive_resource_limits=limits,
        head_content_length=lambda _url: 4_096,
        current_free_bytes=lambda _root: 8_000_000_000_000_000,
    )
    start = 1_735_689_600_000_000_000
    end = 1_767_225_600_000_000_000
    plan = adapter.plan(
        ProviderPlanningRequest(
            data_requirements_id="d" * 64,
            source_binding_id="sealed-source/v1",
            provider_adapter_id=provider.BINANCE_ADAPTER_ID,
            provider_capability_id=provider.BINANCE_CAPABILITY_ID,
            venue="BINANCE",
            market_type="spot",
            instrument_selectors=tuple(selectors),
            streams=tuple(streams),
            required_metadata_field_ids=("price_precision",),
            window=_window(start_ns=start, end_ns=end),
            acquisition_policy_ref=provider.BINANCE_ACQUISITION_POLICY_REF,
        )
    )
    root = tmp_path_factory.mktemp("p1y-156-preflight")
    with StagingArtifactStore(root) as store:
        estimate = adapter.preflight(
            plan,
            _policy(root),
            artifact_store=store,
        )
    assert estimate is not None
    return (
        provider,
        acquisition,
        estimate,
        sum(len(item.archive_requests) for item in plan.items),
        156 * ((end - start) // 300_000_000_000),
    )


def test_p1y_156_stream_preflight_bounds_all_reachable_archive_evidence(
    p1y_156_stream_preflight: tuple[ModuleType, ModuleType, object, int, int],
) -> None:
    provider, _acquisition, estimate, planned_path_count, _row_count = (
        p1y_156_stream_preflight
    )
    stream_count = 156
    monthly_count = 12
    daily_fallback_count = 365
    retry_count = 3

    assert planned_path_count == stream_count * (monthly_count + daily_fallback_count)
    assert estimate.component_bytes["archive_zip"] == (
        planned_path_count
        * retry_count
        * provider.ArchiveResourceLimits(
            maximum_compressed_bytes=4_096,
            maximum_uncompressed_bytes=32_768,
            maximum_compression_ratio=50,
            maximum_rows=2_000_000,
        ).maximum_compressed_bytes
    )
    assert estimate.component_bytes["archive_checksum"] == (
        planned_path_count * retry_count * provider.MAX_CHECKSUM_RESPONSE_BYTES
    )
    assert estimate.component_bytes["archive_member"] == (
        planned_path_count * retry_count * 32_768
    )


def test_p1y_156_stream_preflight_sqlite_bound_includes_record_and_indexes(
    p1y_156_stream_preflight: tuple[ModuleType, ModuleType, object, int, int],
) -> None:
    provider, acquisition, estimate, _planned_path_count, row_count = (
        p1y_156_stream_preflight
    )

    assert provider.SQLITE_INDEX_AND_METADATA_BYTES_PER_CANDIDATE == (
        3 * acquisition.MAX_CANDIDATE_RECORD_BYTES
    )
    assert estimate.component_bytes["sqlite_state"] == (
        row_count
        * (
            acquisition.MAX_CANDIDATE_RECORD_BYTES
            + provider.SQLITE_INDEX_AND_METADATA_BYTES_PER_CANDIDATE
        )
        + provider.SQLITE_STATE_FIXED_OVERHEAD_BYTES
    )
    assert estimate.minimum_free_after_bytes == 25_000_000_000


def test_preflight_models_optional_archive_404_but_rejects_unknown_measurement(
    tmp_path: Path,
) -> None:
    provider = _module()
    assert hasattr(provider, "ArchivePreflightProbe")
    probes: list[str] = []

    def probe(url: str) -> object:
        probes.append(url)
        if "/monthly/" in url:
            return provider.ArchivePreflightProbe(status=200, content_length=4_096)
        return provider.ArchivePreflightProbe(status=404, content_length=None)

    adapter = _adapter(
        lambda _url: pytest.fail("preflight performed GET"),
        lambda _url, _params: pytest.fail("preflight performed REST GET"),
        archive_preflight_probe=probe,
        current_free_bytes=lambda _root: 1_000_000_000_000,
    )
    start = 1_735_689_600_000_000_000
    end = 1_738_368_000_000_000_000
    with StagingArtifactStore(tmp_path) as store:
        estimate = adapter.preflight(
            _plan(adapter, _window(start_ns=start, end_ns=end)),
            _policy(tmp_path),
            artifact_store=store,
        )

    assert estimate is not None
    assert estimate.artifact_count == 1
    assert estimate.remote_source_bytes >= 4_096
    assert any("/monthly/" in url for url in probes)
    assert any("/daily/" in url for url in probes)

    def unknown(url: str) -> object:
        if "/monthly/" in url:
            return provider.ArchivePreflightProbe(status=200, content_length=None)
        return provider.ArchivePreflightProbe(status=404, content_length=None)

    unknown_adapter = _adapter(
        lambda _url: pytest.fail("preflight performed GET"),
        lambda _url, _params: pytest.fail("preflight performed REST GET"),
        archive_preflight_probe=unknown,
        current_free_bytes=lambda _root: 100_000_000_000,
    )
    with StagingArtifactStore(tmp_path) as store:
        with pytest.raises(
            Exception,
            match="content length|unknown|measurement|preflight",
        ):
            unknown_adapter.preflight(
                _plan(unknown_adapter, _window(start_ns=start, end_ns=end)),
                _policy(tmp_path),
                artifact_store=store,
            )


def test_candidate_state_and_free_space_use_the_pinned_session_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = _module()
    root = tmp_path / "generation"
    store = StagingArtifactStore(root)
    pinned = tmp_path / "pinned-generation"
    outside = tmp_path / "outside"
    outside.mkdir()
    root.rename(pinned)
    root.symlink_to(outside, target_is_directory=True)
    adapter = _adapter(
        lambda _url: pytest.fail("preflight performed archive GET"),
        lambda _url, _params: pytest.fail("preflight performed REST GET"),
    )
    adapter._current_free_bytes = None
    start = 1_735_689_600_000_000_000
    plan = _plan(
        adapter,
        _window(start_ns=start, end_ns=start + 300_000_000_000),
    )
    policy = _policy(root)
    monkeypatch.setattr(
        provider.os,
        "statvfs",
        lambda _path: pytest.fail("free-space probe followed a lexical path"),
    )

    try:
        estimate = adapter.preflight(plan, policy, artifact_store=store)
        assert estimate is not None
        table = provider._CandidateTable(store)
        try:
            table.rebuild_gaps(
                stream_id="pinned-stream",
                first_open_ns=None,
                last_open_ns=None,
                duration_ns=300_000_000_000,
            )
            assert list(outside.iterdir()) == []
            assert tuple(pinned.rglob("*.sqlite3"))
        finally:
            table.close()
        assert list(outside.iterdir()) == []
        assert not tuple(pinned.rglob("*.sqlite3*"))
    finally:
        store.close()


def test_binance_fetch_retains_only_content_addressed_response_references(
    tmp_path: Path,
) -> None:
    provider = _module()
    zip_body = base64.b64decode(
        (FIXTURES / "BTCUSDT-5m-2025-01-01.zip.b64").read_text().strip(),
        validate=True,
    )
    checksum_body = (FIXTURES / "BTCUSDT-5m-2025-01-01.zip.CHECKSUM").read_bytes()

    def archive_request(url: str) -> object:
        return provider.RawHttpResponse(
            final_url=url,
            status=200,
            headers={"Content-Type": "application/octet-stream"},
            body=checksum_body if url.endswith(".CHECKSUM") else zip_body,
        )

    adapter = _adapter(
        archive_request,
        lambda _url, _params: pytest.fail("verified archive used REST"),
    )
    start = 1_735_689_600_000_000_000
    result = _fetch(
        adapter,
        _plan(adapter, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )

    responses = [
        response
        for artifact in result.artifacts
        for response in getattr(artifact, "responses", ())
    ]
    assert responses
    for response in responses:
        assert not hasattr(response, "body")
        reference = response.body_reference
        assert reference.relative_path == (f"raw/sha256/{response.body_sha256}")
        path = tmp_path / reference.relative_path
        assert path.is_file()
        assert path.stat().st_size == reference.size_bytes
        assert __import__("hashlib").sha256(path.read_bytes()).hexdigest() == (
            reference.sha256
        )
    assert not isinstance(result.candidates, tuple)


def test_checksum_verified_resume_reuses_zip_without_second_zip_get(
    tmp_path: Path,
) -> None:
    provider = _module()
    zip_body = base64.b64decode(
        (FIXTURES / "BTCUSDT-5m-2025-01-01.zip.b64").read_text().strip(),
        validate=True,
    )
    checksum_body = (FIXTURES / "BTCUSDT-5m-2025-01-01.zip.CHECKSUM").read_bytes()

    def first_request(url: str) -> object:
        return provider.RawHttpResponse(
            url,
            200,
            {},
            checksum_body if url.endswith(".CHECKSUM") else zip_body,
        )

    start = 1_735_689_600_000_000_000
    first = _adapter(
        first_request,
        lambda _url, _params: pytest.fail("verified archive used REST"),
    )
    plan = _plan(first, _window(start_ns=start, end_ns=start + 300_000_000_000))
    assert _fetch(first, plan, _policy(tmp_path)).child_outcomes[0].outcome is (
        OutcomeCode.SUCCESS
    )

    second_calls: list[str] = []

    def second_request(url: str) -> object:
        second_calls.append(url)
        if not url.endswith(".CHECKSUM"):
            pytest.fail("checksum-verified staged ZIP was downloaded again")
        return provider.RawHttpResponse(url, 200, {}, checksum_body)

    second = _adapter(
        second_request,
        lambda _url, _params: pytest.fail("resumed archive used REST"),
    )
    result = _fetch(
        second,
        _plan(second, _window(start_ns=start, end_ns=start + 300_000_000_000)),
        _policy(tmp_path),
    )

    assert result.child_outcomes[0].outcome is OutcomeCode.SUCCESS
    assert len(second_calls) == 1
    assert second_calls[0].endswith(".CHECKSUM")
