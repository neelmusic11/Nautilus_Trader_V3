from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
import gc
import importlib
import inspect
from pathlib import Path
import threading
from types import ModuleType
import weakref

import pytest

from ntv4.validation.contracts import (
    DATA_REQUIREMENTS_SCHEMA_VERSION,
    PROVIDER_CAPABILITY_SCHEMA_VERSION,
    DataRequirements,
    DataStreamWarmup,
    InstrumentRole,
    InstrumentSelector,
    MarketType,
    ProviderCapability,
    ProviderStreamCapability,
    StrategyExtensionPayload,
    StreamKind,
    StreamRequirement,
)
from ntv4.validation.registry import (
    FactoryRegistration,
    ReviewedRegistry,
    SourceLock,
)
from ntv4.validation.outcomes import ChildOutcome, OutcomeCode
from ntv4.validation.window import (
    RESOLVED_WINDOW_SCHEMA_VERSION,
    ResolvedWindow,
    WindowMode,
)


NS_PER_MINUTE = 60_000_000_000
SHA_A = "a" * 64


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
        duration_ns=str(15 * NS_PER_MINUTE),
        price_type="last",
        aggregation_type="external",
        required_provider_capability_id="fixture-candles/v2",
    )
    return DataRequirements(
        schema_version=DATA_REQUIREMENTS_SCHEMA_VERSION,
        strategy_adapter_id="mean_revert_eur/v2",
        source_binding_id="binding:mean-revert-eur-v2",
        provider_adapter_id="fixture_public/v2",
        provider_capability_id="fixture-candles/v2",
        venue="XEUR",
        market_type=MarketType.SPOT,
        instrument_selectors=(selector,),
        streams=(stream,),
        warmup=(
            DataStreamWarmup(
                stream_id=stream.stream_id,
                minimum_observations=1,
                max_staleness_ns=str(2 * 15 * NS_PER_MINUTE),
            ),
        ),
        cutoff_alignment_ns=str(15 * NS_PER_MINUTE),
        required_metadata_field_ids=("price_precision",),
        strategy_extension=StrategyExtensionPayload.create(
            schema_version="mean-revert-extension/v3",
            payload={"secret_strategy_value": "must-not-cross-boundary"},
        ),
    )


def _window() -> ResolvedWindow:
    start = 1_767_225_600_000_000_000
    end = start + (30 * NS_PER_MINUTE)
    return ResolvedWindow(
        schema_version=RESOLVED_WINDOW_SCHEMA_VERSION,
        mode=WindowMode.EXPLICIT,
        start_utc="2026-01-01T00:00:00Z",
        end_exclusive_utc="2026-01-01T00:30:00Z",
        start_ns=str(start),
        end_exclusive_ns=str(end),
        resolution_time_utc="2026-01-02T00:00:00Z",
        resolution_time_ns="1767312000000000000",
        settle_buffer_seconds=0,
        settled_through_ns="1767312000000000000",
        cutoff_alignment_ns=str(15 * NS_PER_MINUTE),
        lookback=None,
    )


def _capability() -> ProviderCapability:
    return ProviderCapability(
        schema_version=PROVIDER_CAPABILITY_SCHEMA_VERSION,
        capability_id="fixture-candles/v2",
        provider_adapter_id="fixture_public/v2",
        venues=("XEUR",),
        market_types=(MarketType.SPOT,),
        stream_capabilities=(
            ProviderStreamCapability(
                capability_id="fixture-candles/v2",
                data_kind=StreamKind.BAR,
                duration_ns=str(15 * NS_PER_MINUTE),
                price_type="last",
                aggregation_type="external",
            ),
        ),
        selector_schema_versions=("fixture-selector/v2",),
    )


class _RecordingProvider:
    adapter_id = "fixture_public/v2"
    capability = _capability()

    def __init__(self) -> None:
        self.requests: list[object] = []
        self.fetches: list[tuple[object, object]] = []

    def plan(self, request: object) -> tuple[str, ...]:
        self.requests.append(request)
        return ("opaque-provider-plan",)

    def fetch(
        self,
        plan: object,
        storage_policy: object,
        artifact_store: object,
    ) -> object:
        self.fetches.append((plan, storage_policy))
        acquisition = _module("ntv4.validation.acquisition")
        return acquisition.ProviderFetchResult(
            candidates=(),
            artifacts=(),
            child_outcomes=(ChildOutcome("sol_eur_15m", OutcomeCode.SUCCESS),),
        )


class _ResultProvider(_RecordingProvider):
    def __init__(self, result: object) -> None:
        super().__init__()
        self._result = result
        self.capability = _capability()

    def fetch(
        self,
        plan: object,
        storage_policy: object,
        artifact_store: object,
    ) -> object:
        self.fetches.append((plan, storage_policy))
        return self._result


def _registry(provider: object) -> ReviewedRegistry[object]:
    return ReviewedRegistry(
        (
            FactoryRegistration(
                registry_id="fixture_public/v2",
                source_lock=SourceLock("fixture-provider.py", SHA_A),
                factory=lambda: provider,
            ),
        )
    )


def _coordinate(
    acquisition: ModuleType,
    requirements: object,
    window: object,
    policy: object,
    provider_id: str,
    provider_registry: object,
) -> object:
    with acquisition.StagingArtifactStore(policy.generation_root) as store:
        return acquisition.coordinate_acquisition(
            requirements,
            window,
            policy,
            provider_id,
            provider_registry,
            artifact_store=store,
        )


def test_coordinator_has_only_the_fixed_generic_authority_surface(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    signature = inspect.signature(acquisition.coordinate_acquisition)
    assert tuple(signature.parameters) == (
        "requirements",
        "window",
        "storage_policy",
        "provider_id",
        "provider_registry",
        "artifact_store",
    )
    assert signature.parameters["artifact_store"].kind is inspect.Parameter.KEYWORD_ONLY
    assert all(
        parameter.kind not in (parameter.VAR_KEYWORD, parameter.VAR_POSITIONAL)
        for parameter in signature.parameters.values()
    )

    provider = _RecordingProvider()
    policy = acquisition.AcquisitionStoragePolicy(
        generation_root=tmp_path,
        acquisition_policy_ref="fixture_archive_rest/v1",
        minimum_free_after_bytes=25_000_000_000,
    )
    with pytest.raises(TypeError, match="DataRequirements"):
        _coordinate(
            acquisition,
            "strategy: yaml",  # type: ignore[arg-type]
            _window(),
            policy,
            "fixture_public/v2",
            _registry(provider),
        )
    with acquisition.StagingArtifactStore(tmp_path) as store:
        with pytest.raises(TypeError):
            acquisition.coordinate_acquisition(
                _requirements(),
                _window(),
                policy,
                "fixture_public/v2",
                _registry(provider),
                artifact_store=store,
                provider_symbol="SOLEUR",  # type: ignore[call-arg]
            )


def test_coordinator_passes_only_a_deeply_frozen_common_provider_view(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    requirements = _requirements()
    provider = _RecordingProvider()
    policy = acquisition.AcquisitionStoragePolicy(
        generation_root=tmp_path,
        acquisition_policy_ref="fixture_archive_rest/v1",
        minimum_free_after_bytes=25_000_000_000,
    )

    result = _coordinate(
        acquisition,
        requirements,
        _window(),
        policy,
        "fixture_public/v2",
        _registry(provider),
    )

    assert result.outcome.value == 0
    assert result.provider_plan == ("opaque-provider-plan",)
    assert len(provider.requests) == 1
    request = provider.requests[0]
    assert request.data_requirements_id == requirements.requirements_id
    assert request.provider_adapter_id == "fixture_public/v2"
    assert request.instrument_selectors[0].selector_payload == {
        "instrument_code": "SOL-EUR"
    }
    assert request.streams[0].duration_ns == str(15 * NS_PER_MINUTE)
    assert not hasattr(request, "strategy_extension")
    assert not hasattr(request, "requirements")
    with pytest.raises(TypeError):
        request.instrument_selectors[0].selector_payload["extra"] = True


def test_coordinator_revalidates_provider_identity_and_capability_before_plan(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    provider = _RecordingProvider()
    policy = acquisition.AcquisitionStoragePolicy(
        generation_root=tmp_path,
        acquisition_policy_ref="fixture_archive_rest/v1",
        minimum_free_after_bytes=25_000_000_000,
    )

    with pytest.raises(ValueError, match="provider.*mismatch|adapter mismatch"):
        _coordinate(
            acquisition,
            replace(_requirements(), provider_adapter_id="other_provider/v1"),
            _window(),
            policy,
            "fixture_public/v2",
            _registry(provider),
        )
    assert provider.requests == []


def test_coordinator_reconstructs_mutated_nested_authorities_before_planning(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    policy = acquisition.AcquisitionStoragePolicy(
        generation_root=tmp_path,
        acquisition_policy_ref="fixture_archive_rest/v1",
        minimum_free_after_bytes=25_000_000_000,
    )

    requirements = _requirements()
    object.__setattr__(
        requirements.instrument_selectors[0],
        "selector_payload_sha256",
        "0" * 64,
    )
    provider = _RecordingProvider()
    with pytest.raises(ValueError, match="payload|hash|sha256"):
        _coordinate(
            acquisition,
            requirements,
            _window(),
            policy,
            "fixture_public/v2",
            _registry(provider),
        )
    assert provider.requests == []

    window = _window()
    object.__setattr__(window, "start_ns", window.end_exclusive_ns)
    provider = _RecordingProvider()
    with pytest.raises(ValueError, match="window|start|disagree"):
        _coordinate(
            acquisition,
            _requirements(),
            window,
            policy,
            "fixture_public/v2",
            _registry(provider),
        )
    assert provider.requests == []

    mutated_policy = acquisition.AcquisitionStoragePolicy(
        generation_root=tmp_path,
        acquisition_policy_ref="fixture_archive_rest/v1",
        minimum_free_after_bytes=25_000_000_000,
    )
    object.__setattr__(mutated_policy, "minimum_free_after_bytes", 0)
    provider = _RecordingProvider()
    with pytest.raises(ValueError, match="free|floor|bytes"):
        _coordinate(
            acquisition,
            _requirements(),
            _window(),
            mutated_policy,
            "fixture_public/v2",
            _registry(provider),
        )
    assert provider.requests == []

    provider = _RecordingProvider()
    provider.capability = _capability()
    object.__setattr__(provider.capability, "schema_version", "forged/v1")
    with pytest.raises(ValueError, match="capability|schema"):
        _coordinate(
            acquisition,
            _requirements(),
            _window(),
            policy,
            "fixture_public/v2",
            _registry(provider),
        )
    assert provider.requests == []


@pytest.mark.parametrize(
    "outcomes",
    (
        (),
        (
            ChildOutcome("sol_eur_15m", OutcomeCode.SUCCESS),
            ChildOutcome("sol_eur_15m", OutcomeCode.SUCCESS),
        ),
        (ChildOutcome("unknown-stream", OutcomeCode.SUCCESS),),
    ),
)
def test_coordinator_requires_one_terminal_outcome_per_requested_stream(
    tmp_path: Path,
    outcomes: tuple[ChildOutcome, ...],
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    result = acquisition.ProviderFetchResult(
        candidates=(),
        artifacts=(),
        child_outcomes=outcomes,
    )
    provider = _ResultProvider(result)
    with pytest.raises(ValueError, match="outcome|stream|duplicate|missing|unknown"):
        _coordinate(
            acquisition,
            _requirements(),
            _window(),
            acquisition.AcquisitionStoragePolicy(
                generation_root=tmp_path,
                acquisition_policy_ref="fixture_archive_rest/v1",
                minimum_free_after_bytes=25_000_000_000,
            ),
            "fixture_public/v2",
            _registry(provider),
        )


def test_coordinator_rejects_candidate_incompatible_with_requested_stream(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    normalization = _module("ntv4.validation.normalization")
    candidate = normalization.ProviderBarCandidate(
        data_requirements_id=_requirements().requirements_id,
        provider_adapter_id="fixture_public/v2",
        instrument_id="SOL-EUR.XEUR",
        venue="XEUR",
        market_type="spot",
        bar_interval_ns=str(5 * NS_PER_MINUTE),
        source_open_ns="1767225600000000000",
        source_close_inclusive_ns="1767225899999000000",
        source_unit_ns="1000000",
        open="100",
        high="102",
        low="99",
        close="101",
        volume="3",
        source_artifact_id="fixture:wrong-stream",
        source_row_number=1,
    )
    result = acquisition.ProviderFetchResult(
        candidates=(candidate,),
        artifacts=(),
        child_outcomes=(ChildOutcome("sol_eur_15m", OutcomeCode.SUCCESS),),
    )
    provider = _ResultProvider(result)
    with pytest.raises(ValueError, match="candidate|stream|duration|capability"):
        _coordinate(
            acquisition,
            _requirements(),
            _window(),
            acquisition.AcquisitionStoragePolicy(
                generation_root=tmp_path,
                acquisition_policy_ref="fixture_archive_rest/v1",
                minimum_free_after_bytes=25_000_000_000,
            ),
            "fixture_public/v2",
            _registry(provider),
        )


@pytest.mark.parametrize(
    "fault", ["interrupted", "vanished", "invalid-chunk", "digest"]
)
def test_staging_rejects_partial_artifacts_and_allows_retry(
    tmp_path: Path, fault: str
) -> None:
    acquisition = _module("ntv4.validation.acquisition")

    def parts():
        yield b"first"
        if fault == "vanished":
            (temporary,) = (tmp_path / "raw" / "tmp").glob("part-*")
            temporary.unlink()
        if fault in {"interrupted", "vanished"}:
            raise OSError("fixture read interrupted")
        yield bytearray(b"second") if fault == "invalid-chunk" else b"second"

    expected = {
        "interrupted": (OSError, "fixture read interrupted"),
        "vanished": (OSError, "fixture read interrupted"),
        "invalid-chunk": (TypeError, "exact bytes"),
        "digest": (ValueError, "digest does not match"),
    }
    error, message = expected[fault]
    with acquisition.StagingArtifactStore(tmp_path) as store:
        with pytest.raises(error, match=message):
            store.put_stream(capability="raw", chunks=parts(), expected_sha256=SHA_A)
        assert not any(path.is_file() for path in tmp_path.rglob("*"))
        ref = store.put_stream(capability="raw", chunks=(b"first", b"second"))
        assert b"".join(store.iter_chunks(ref)) == b"firstsecond"


def test_staging_digest_resume_rechecks_existing_content(tmp_path: Path) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    with acquisition.StagingArtifactStore(tmp_path) as store:
        ref = store.put_stream(capability="rest", chunks=(b"part",))
        lookup = {"capability": "rest", "expected_sha256": ref.sha256}
        resumed = store.resume_verified_digest(**lookup)
        assert store.owns_reference(resumed) and resumed == ref
        assert store.put_stream(capability="rest", chunks=(b"p", b"art")) == ref
        with pytest.raises(ValueError, match="target is unavailable"):
            store.resume_verified_digest(capability="rest", expected_sha256=SHA_A)
        existing = tmp_path / ref.relative_path
        existing.write_bytes(b"lost")
        with pytest.raises(ValueError, match="digest or size mismatch"):
            store.resume_verified_digest(**lookup)
        with pytest.raises(ValueError, match="digest or size mismatch"):
            store.put_stream(capability="rest", chunks=(b"part",))
        assert existing.read_bytes() == b"lost"
        assert [p for p in tmp_path.rglob("*") if p.is_file()] == [existing]


def test_staging_revokes_all_live_candidate_leases(tmp_path: Path) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    rows = (_candidate_for_stream_capability_test(),)
    with acquisition.StagingArtifactStore(tmp_path) as store:
        first = acquisition.ProviderCandidateStream.create(store, rows, maximum_count=1)
        second = acquisition.ProviderCandidateStream.create(
            store, rows, maximum_count=1
        )
        assert first is not second and first.spool_path == second.spool_path
        assert first.spool_path.is_file()
        for _ in range(2):
            store.revoke()
            assert not first.spool_path.exists()
            for handle in (first, second):
                with pytest.raises(RuntimeError, match="closed"):
                    tuple(handle)
            with pytest.raises(RuntimeError, match="store is closed"):
                store.put_stream(capability="raw", chunks=(b"blocked",))


def test_staging_artifact_store_streams_content_addressed_parts_and_verified_resume(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    body = b"part-a" + b"part-b" + b"part-c"
    digest = __import__("hashlib").sha256(body).hexdigest()
    yielded: list[bytes] = []

    def chunks() -> object:
        for chunk in (b"part-a", b"part-b", b"part-c"):
            yielded.append(chunk)
            yield chunk

    store = acquisition.StagingArtifactStore(tmp_path)
    reference = store.put_stream(
        capability="raw",
        chunks=chunks(),
        expected_sha256=digest,
    )

    assert yielded == [b"part-a", b"part-b", b"part-c"]
    assert reference == acquisition.StoredArtifactReference(
        capability="raw",
        relative_path=f"raw/sha256/{digest}",
        sha256=digest,
        size_bytes=len(body),
    )
    assert b"".join(store.iter_chunks(reference, chunk_size=3)) == body

    resumed = store.resume_verified(
        capability="raw",
        expected_sha256=digest,
        expected_size_bytes=len(body),
    )
    assert resumed == reference
    (tmp_path / reference.relative_path).write_bytes(b"tampered")
    with pytest.raises(ValueError, match="resume|digest|hash|size|tamper"):
        store.resume_verified(
            capability="raw",
            expected_sha256=digest,
            expected_size_bytes=len(body),
        )


def test_staging_artifact_store_rejects_symlinked_ancestor_without_escape(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    outside = tmp_path / "outside"
    outside.mkdir()
    linked = tmp_path / "linked"
    linked.symlink_to(outside, target_is_directory=True)

    with pytest.raises((OSError, ValueError), match="root|symlink|confined|unsafe"):
        acquisition.StagingArtifactStore(linked / "generation")

    assert list(outside.iterdir()) == []


def test_staging_artifact_store_uses_pinned_root_after_lexical_root_swap(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    root = tmp_path / "generation"
    store = acquisition.StagingArtifactStore(root)
    pinned = tmp_path / "pinned-generation"
    root.rename(pinned)
    outside = tmp_path / "outside"
    outside.mkdir()
    root.symlink_to(outside, target_is_directory=True)

    reference = store.put_stream(capability="raw", chunks=(b"pinned",))

    assert list(outside.iterdir()) == []
    assert (pinned / reference.relative_path).read_bytes() == b"pinned"


def test_staging_artifact_store_never_reads_through_replaced_intermediate(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    root = tmp_path / "generation"
    store = acquisition.StagingArtifactStore(root)
    reference = store.put_stream(capability="raw", chunks=(b"bound-body",))
    original_raw = tmp_path / "original-raw"
    (root / "raw").rename(original_raw)
    outside = tmp_path / "outside"
    outside_target = outside / "sha256" / reference.sha256
    outside_target.parent.mkdir(parents=True)
    outside_target.write_bytes(b"bound-body")
    (root / "raw").symlink_to(outside, target_is_directory=True)

    with pytest.raises((OSError, ValueError), match="root|symlink|confined|unsafe"):
        next(store.iter_chunks(reference))


def test_candidate_stream_is_replayable_and_coordinator_does_not_tuple_copy(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    normalization = _module("ntv4.validation.normalization")
    requirements = _requirements()
    duration = 15 * NS_PER_MINUTE
    start = int(_window().start_ns)

    def candidates() -> object:
        for index in range(2):
            opened = start + index * duration
            yield normalization.ProviderBarCandidate(
                data_requirements_id=requirements.requirements_id,
                provider_adapter_id="fixture_public/v2",
                instrument_id="SOL-EUR.XEUR",
                venue="XEUR",
                market_type="spot",
                bar_interval_ns=str(duration),
                source_open_ns=str(opened),
                source_close_inclusive_ns=str(opened + duration - 1_000_000),
                source_unit_ns="1000000",
                open="100",
                high="102",
                low="99",
                close="101",
                volume="3",
                source_artifact_id="fixture:stream",
                source_row_number=index + 1,
            )

    store = acquisition.StagingArtifactStore(tmp_path)
    stream = acquisition.ProviderCandidateStream.create(store, candidates())
    assert not isinstance(stream, tuple)
    assert tuple(item.source_open_ns for item in stream) == (
        str(start),
        str(start + duration),
    )
    assert tuple(item.source_open_ns for item in stream) == (
        str(start),
        str(start + duration),
    )

    result = acquisition.ProviderFetchResult(
        candidates=stream,
        artifacts=(),
        child_outcomes=(ChildOutcome("sol_eur_15m", OutcomeCode.SUCCESS),),
    )
    provider = _ResultProvider(result)
    coordinated = acquisition.coordinate_acquisition(
        requirements,
        _window(),
        acquisition.AcquisitionStoragePolicy(
            generation_root=tmp_path,
            acquisition_policy_ref="fixture_archive_rest/v1",
            minimum_free_after_bytes=25_000_000_000,
        ),
        "fixture_public/v2",
        _registry(provider),
        artifact_store=store,
    )
    assert not isinstance(coordinated.candidates, tuple)
    assert coordinated.candidates is stream
    assert coordinated.candidates.spool_path == stream.spool_path
    assert len(tuple(coordinated.candidates)) == 2

    source = inspect.getsource(acquisition.coordinate_acquisition)
    assert "tuple(_snapshot_candidate" not in source
    stream.close()
    store.close()


def test_candidate_stream_rejects_tampered_existing_digest_before_reuse(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    normalization = _module("ntv4.validation.normalization")
    requirements = _requirements()
    opened = int(_window().start_ns)
    duration = 15 * NS_PER_MINUTE

    def candidate() -> object:
        return normalization.ProviderBarCandidate(
            data_requirements_id=requirements.requirements_id,
            provider_adapter_id="fixture_public/v2",
            instrument_id="SOL-EUR.XEUR",
            venue="XEUR",
            market_type="spot",
            bar_interval_ns=str(duration),
            source_open_ns=str(opened),
            source_close_inclusive_ns=str(opened + duration - 1_000_000),
            source_unit_ns="1000000",
            open="100",
            high="102",
            low="99",
            close="101",
            volume="3",
            source_artifact_id="fixture:stream",
            source_row_number=1,
        )

    store = acquisition.StagingArtifactStore(tmp_path)
    first = acquisition.ProviderCandidateStream.create(store, (candidate(),))
    first.spool_path.write_bytes(b"tampered-existing-spool")

    with pytest.raises(ValueError, match="candidate|spool|digest|existing|tamper"):
        acquisition.ProviderCandidateStream.create(store, (candidate(),))
    first.close()
    store.close()


def test_candidate_stream_has_explicit_transient_cleanup_lifecycle(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    normalization = _module("ntv4.validation.normalization")
    requirements = _requirements()
    opened = int(_window().start_ns)
    duration = 15 * NS_PER_MINUTE
    candidate = normalization.ProviderBarCandidate(
        data_requirements_id=requirements.requirements_id,
        provider_adapter_id="fixture_public/v2",
        instrument_id="SOL-EUR.XEUR",
        venue="XEUR",
        market_type="spot",
        bar_interval_ns=str(duration),
        source_open_ns=str(opened),
        source_close_inclusive_ns=str(opened + duration - 1_000_000),
        source_unit_ns="1000000",
        open="100",
        high="102",
        low="99",
        close="101",
        volume="3",
        source_artifact_id="fixture:stream",
        source_row_number=1,
    )
    store = acquisition.StagingArtifactStore(tmp_path)
    stream = acquisition.ProviderCandidateStream.create(store, (candidate,))
    spool_path = stream.spool_path

    stream.close()

    assert not spool_path.exists()
    assert not any(
        path.is_file() for path in tmp_path.rglob("*") if "candidate" in path.name
    )
    with pytest.raises(RuntimeError, match="closed|clean|lifecycle"):
        tuple(stream)
    store.close()


def _candidate_for_stream_capability_test() -> object:
    normalization = _module("ntv4.validation.normalization")
    requirements = _requirements()
    opened = int(_window().start_ns)
    duration = 15 * NS_PER_MINUTE
    return normalization.ProviderBarCandidate(
        data_requirements_id=requirements.requirements_id,
        provider_adapter_id="fixture_public/v2",
        instrument_id="SOL-EUR.XEUR",
        venue="XEUR",
        market_type="spot",
        bar_interval_ns=str(duration),
        source_open_ns=str(opened),
        source_close_inclusive_ns=str(opened + duration - 1_000_000),
        source_unit_ns="1000000",
        open="100",
        high="102",
        low="99",
        close="101",
        volume="3",
        source_artifact_id="fixture:stream-capability",
        source_row_number=1,
    )


def _acquire_result(store: object, fetched: object) -> object:
    acquisition = _module("ntv4.validation.acquisition")
    return acquisition.coordinate_acquisition(
        _requirements(),
        _window(),
        acquisition.AcquisitionStoragePolicy(
            generation_root=store.root,
            acquisition_policy_ref="fixture_archive_rest/v1",
            minimum_free_after_bytes=25_000_000_000,
        ),
        "fixture_public/v2",
        _registry(_ResultProvider(fetched)),
        artifact_store=store,
    )


@pytest.mark.parametrize("streamed", [False, True], ids=["tuple", "stream"])
@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("data_requirements_id", SHA_A, "requirements identity"),
        ("provider_adapter_id", "other_fixture/v2", "adapter identity"),
        ("venue", "OTHER", "venue mismatch"),
        ("market_type", "future", "market type mismatch"),
        ("source_open_ns", -1_000_000, "outside the requested window"),
        (
            "source_open_ns",
            15 * NS_PER_MINUTE + 1_000_000,
            "outside the requested window",
        ),
        ("source_open_ns", 15 * NS_PER_MINUTE, None),
    ],
    ids=["requirements", "adapter", "venue", "market", "early", "late", "exact-end"],
)
def test_acquisition_checks_each_returned_bar(
    tmp_path: Path, streamed: bool, field: str, value: str | int, reason: str | None
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    first = _candidate_for_stream_capability_test()
    if field == "source_open_ns":
        second = replace(
            first,
            source_open_ns=str(int(first.source_open_ns) + value),
            source_close_inclusive_ns=str(int(first.source_close_inclusive_ns) + value),
        )
    else:
        second = replace(first, **{field: value})
    rows = (first, second)
    with acquisition.StagingArtifactStore(tmp_path) as store:
        candidates = (
            acquisition.ProviderCandidateStream.create(store, rows, maximum_count=2)
            if streamed
            else rows
        )
        fetched = acquisition.ProviderFetchResult(
            candidates=candidates,
            artifacts=(),
            child_outcomes=(ChildOutcome("sol_eur_15m", OutcomeCode.SUCCESS),),
        )
        if reason is not None:
            with pytest.raises(ValueError, match=reason):
                _acquire_result(store, fetched)
        else:
            result = _acquire_result(store, fetched)
            assert result.outcome is OutcomeCode.SUCCESS
            assert tuple(result.candidates) == rows
            assert store.owns_candidate_stream(result.candidates)
            if streamed:
                assert result.candidates is candidates
            result.candidates.close()
        if streamed:
            candidates.close()
        assert not any(path.is_file() for path in tmp_path.rglob("*"))


@pytest.mark.parametrize(
    ("kind", "error", "reason"),
    [
        ("untyped", TypeError, "exact ProviderFetchResult"),
        ("unnamed", ValueError, "one named child outcome"),
        ("optional", ValueError, "terminal and required"),
    ],
)
def test_acquisition_requires_a_typed_result_and_mandatory_outcomes(
    tmp_path: Path, kind: str, error: type[Exception], reason: str
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    outcome = (
        OutcomeCode.SUCCESS
        if kind == "unnamed"
        else ChildOutcome(
            "sol_eur_15m", OutcomeCode.SUCCESS, required=kind != "optional"
        )
    )
    fetched = acquisition.ProviderFetchResult(
        candidates=(), artifacts=(), child_outcomes=(outcome,)
    )
    if kind == "untyped":
        from types import SimpleNamespace

        fetched = SimpleNamespace(**vars(fetched))
    with acquisition.StagingArtifactStore(tmp_path) as store:
        with pytest.raises(error, match=reason):
            _acquire_result(store, fetched)


def test_acquisition_rejects_valid_stream_from_foreign_store(tmp_path: Path) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    rows = (_candidate_for_stream_capability_test(),)
    with (
        acquisition.StagingArtifactStore(tmp_path) as owner,
        acquisition.StagingArtifactStore(tmp_path) as request,
    ):
        assert owner.root == request.root and owner is not request
        stream = acquisition.ProviderCandidateStream.create(
            owner, rows, maximum_count=1
        )
        fetched = acquisition.ProviderFetchResult(
            candidates=stream,
            artifacts=(),
            child_outcomes=(ChildOutcome("sol_eur_15m", OutcomeCode.SUCCESS),),
        )
        with pytest.raises(ValueError, match="foreign staging capability"):
            _acquire_result(request, fetched)
        assert owner.owns_candidate_stream(stream)
        assert tuple(stream) == rows
        stream.close()


def test_candidate_stream_rejects_symlinked_generation_root_without_escape(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    outside = tmp_path / "outside"
    outside.mkdir()
    linked = tmp_path / "linked"
    linked.symlink_to(outside, target_is_directory=True)

    with pytest.raises(
        (TypeError, ValueError, OSError),
        match="candidate|generation|root|store|symlink|capability|unsafe",
    ):
        store = acquisition.StagingArtifactStore(linked / "generation")
        acquisition.ProviderCandidateStream.create(
            store,
            (_candidate_for_stream_capability_test(),),
        )

    assert list(outside.iterdir()) == []


def test_candidate_stream_create_remains_on_pinned_store_during_ancestor_swap(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    root = tmp_path / "generation"
    store = acquisition.StagingArtifactStore(root)
    pinned = tmp_path / "pinned-generation"
    outside = tmp_path / "outside"
    outside.mkdir()
    candidate = _candidate_for_stream_capability_test()

    def candidates() -> object:
        yield candidate
        root.rename(pinned)
        root.symlink_to(outside, target_is_directory=True)

    stream = acquisition.ProviderCandidateStream.create(store, candidates())
    try:
        assert tuple(stream) == (candidate,)
        assert list(outside.iterdir()) == []
        assert (
            pinned / "working" / "candidate-streams" / "sha256" / stream.sha256
        ).is_file()
    finally:
        stream.close()
        store.close()


def test_candidate_stream_iterate_and_close_never_follow_replaced_ancestor(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    root = tmp_path / "generation"
    store = acquisition.StagingArtifactStore(root)
    candidate = _candidate_for_stream_capability_test()
    stream = acquisition.ProviderCandidateStream.create(store, (candidate,))
    pinned = tmp_path / "pinned-generation"
    root.rename(pinned)
    outside = tmp_path / "outside"
    outside_target = (
        outside / "working" / "candidate-streams" / "sha256" / stream.sha256
    )
    outside_target.parent.mkdir(parents=True)
    outside_target.write_bytes(b"attacker-owned-file")
    root.symlink_to(outside, target_is_directory=True)

    assert tuple(stream) == (candidate,)
    stream.close()
    store.close()

    assert outside_target.read_bytes() == b"attacker-owned-file"
    assert not (
        pinned / "working" / "candidate-streams" / "sha256" / stream.sha256
    ).exists()


def test_coordinator_forwards_one_exact_store_capability_to_provider_and_spool(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    candidate = _candidate_for_stream_capability_test()

    class StoreAwareProvider(_RecordingProvider):
        def __init__(self) -> None:
            super().__init__()
            self.artifact_store: object | None = None

        def fetch(
            self,
            plan: object,
            storage_policy: object,
            artifact_store: object,
        ) -> object:
            self.fetches.append((plan, storage_policy))
            self.artifact_store = artifact_store
            raw = artifact_store.put_stream(capability="raw", chunks=(b"raw",))
            rest = artifact_store.put_stream(capability="rest", chunks=(b"rest",))
            return acquisition.ProviderFetchResult(
                candidates=(candidate,),
                artifacts=(raw, rest),
                child_outcomes=(ChildOutcome("sol_eur_15m", OutcomeCode.SUCCESS),),
            )

    store = acquisition.StagingArtifactStore(tmp_path / "generation")
    provider = StoreAwareProvider()
    result = acquisition.coordinate_acquisition(
        _requirements(),
        _window(),
        acquisition.AcquisitionStoragePolicy(
            generation_root=store.root,
            acquisition_policy_ref="fixture_archive_rest/v1",
            minimum_free_after_bytes=25_000_000_000,
        ),
        "fixture_public/v2",
        _registry(provider),
        artifact_store=store,
    )
    try:
        assert provider.artifact_store is store
        assert all(store.owns_reference(item) for item in result.artifacts)
        assert store.owns_candidate_stream(result.candidates)
    finally:
        result.candidates.close()
        store.close()


def test_identical_candidate_stream_handles_hold_independent_live_leases(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    candidate = _candidate_for_stream_capability_test()
    store = acquisition.StagingArtifactStore(tmp_path)

    first = acquisition.ProviderCandidateStream.create(store, (candidate,))
    second = acquisition.ProviderCandidateStream.create(store, (candidate,))
    assert first.sha256 == second.sha256
    first.close()
    assert tuple(second) == (candidate,)
    second.close()

    third = acquisition.ProviderCandidateStream.create(store, (candidate,))
    fourth = acquisition.ProviderCandidateStream.create(store, (candidate,))
    fourth.close()
    assert tuple(third) == (candidate,)
    third.close()

    collected = acquisition.ProviderCandidateStream.create(store, (candidate,))
    survivor = acquisition.ProviderCandidateStream.create(store, (candidate,))
    collected_reference = weakref.ref(collected)
    del collected
    gc.collect()
    assert collected_reference() is None
    assert tuple(survivor) == (candidate,)
    survivor.close()
    store.close()

    working = tmp_path / "working"
    assert not working.exists() or not any(
        path.is_file() for path in working.rglob("*")
    )


def test_existing_candidate_spool_validation_and_lease_acquisition_are_atomic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    candidate = _candidate_for_stream_capability_test()
    store = acquisition.StagingArtifactStore(tmp_path)
    first = acquisition.ProviderCandidateStream.create(store, (candidate,))
    registry = store._candidate_stream_leases
    original_acquire = type(registry).acquire
    acquisition_paused = threading.Event()
    allow_acquisition = threading.Event()
    created: list[object] = []
    failures: list[BaseException] = []

    def paused_acquire(
        self: object,
        key: object,
        *,
        validate: Callable[[], None] | None = None,
    ) -> None:
        if self is not registry or validate is None:
            original_acquire(self, key, validate=validate)
            return

        def paused_validation() -> None:
            acquisition_paused.set()
            assert allow_acquisition.wait(timeout=5)
            validate()

        original_acquire(self, key, validate=paused_validation)

    monkeypatch.setattr(type(registry), "acquire", paused_acquire)

    def create_second() -> None:
        try:
            created.append(
                acquisition.ProviderCandidateStream.create(store, (candidate,))
            )
        except BaseException as exc:  # retained for the main-thread assertion
            failures.append(exc)

    worker = threading.Thread(target=create_second, daemon=True)
    worker.start()
    assert acquisition_paused.wait(timeout=5)
    closer = threading.Thread(target=first.close, daemon=True)
    closer.start()
    assert closer.is_alive()
    allow_acquisition.set()
    worker.join(timeout=5)
    closer.join(timeout=5)
    assert not worker.is_alive()
    assert not closer.is_alive()
    assert failures == []
    assert len(created) == 1
    second = created[0]
    try:
        assert tuple(second) == (candidate,)
    finally:
        second.close()
        store.close()


def test_existing_candidate_spool_open_and_lease_share_one_registry_transaction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    candidate = _candidate_for_stream_capability_test()
    store = acquisition.StagingArtifactStore(tmp_path)
    first = acquisition.ProviderCandidateStream.create(store, (candidate,))
    original_open = acquisition.os.open
    open_paused = threading.Event()
    allow_open = threading.Event()
    created: list[object] = []
    failures: list[BaseException] = []
    worker: threading.Thread

    def paused_open(
        path: object,
        flags: int,
        mode: int = 0o777,
        *,
        dir_fd: int | None = None,
    ) -> int:
        if (
            threading.current_thread() is worker
            and path == first.sha256
            and flags == acquisition.os.O_RDONLY | acquisition.os.O_NOFOLLOW
        ):
            open_paused.set()
            assert allow_open.wait(timeout=5)
        return original_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(acquisition.os, "open", paused_open)

    def create_second() -> None:
        try:
            created.append(
                acquisition.ProviderCandidateStream.create(store, (candidate,))
            )
        except BaseException as exc:  # retained for the main-thread assertion
            failures.append(exc)

    worker = threading.Thread(target=create_second, daemon=True)
    worker.start()
    assert open_paused.wait(timeout=5)
    closer = threading.Thread(target=first.close, daemon=True)
    closer.start()
    closer.join(timeout=0.2)
    close_was_coordinated = closer.is_alive()
    allow_open.set()
    worker.join(timeout=5)
    closer.join(timeout=5)

    assert close_was_coordinated
    assert not worker.is_alive()
    assert not closer.is_alive()
    assert failures == []
    assert len(created) == 1
    second = created[0]
    try:
        assert tuple(second) == (candidate,)
    finally:
        second.close()
        store.close()


def test_candidate_stream_enforces_record_and_aggregate_preflight_ceilings(
    tmp_path: Path,
) -> None:
    acquisition = _module("ntv4.validation.acquisition")
    candidate = _candidate_for_stream_capability_test()
    store = acquisition.StagingArtifactStore(tmp_path)
    oversized = replace(candidate, source_artifact_id="x" * 4_096)

    with pytest.raises(
        (TypeError, ValueError),
        match="candidate|record|size|limit|maximum",
    ):
        acquisition.ProviderCandidateStream.create(
            store,
            (oversized,),
            maximum_count=1,
        )
    with pytest.raises(
        (TypeError, ValueError),
        match="candidate|record|count|aggregate|limit|maximum",
    ):
        acquisition.ProviderCandidateStream.create(
            store,
            (candidate, candidate),
            maximum_count=1,
        )

    store.close()
    working = tmp_path / "working"
    assert not working.exists() or not any(
        path.is_file() for path in working.rglob("*")
    )
