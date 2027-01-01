from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import importlib
from pathlib import Path
from types import ModuleType

import pytest
import yaml

from ntv4.validation.storage import ExactRatio, StorageObservationProfile


INHERITED_MINIMUM_FREE_AFTER_BYTES = 25_000_000_000


def _observation_profile() -> StorageObservationProfile:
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


def _frozen_observation_profile() -> StorageObservationProfile:
    return StorageObservationProfile(
        schema_version="nt-v4-storage-observation-profile/v1",
        profile_id="ntv3-observed-v1",
        canonical_sha256="b" * 64,
        evidence=(),
        retained_bytes_per_row=ExactRatio(211, 1),
        retained_materialization_count=3,
        canonical_trace_bytes_per_evaluation=ExactRatio(76_873, 2),
        compression_ratio=ExactRatio(4_389, 41_693),
        planning_margin=ExactRatio(13, 10),
        fixed_evidence_bytes=50_410,
    )


def _exact_sources(module: ModuleType, second_length: int) -> tuple[object, ...]:
    return (
        module.ExactSourceArtifact(
            artifact_id="period-a:zip",
            canonical_url="https://public.invalid/a.zip",
            content_length=100,
        ),
        module.ExactSourceArtifact(
            artifact_id="period-a:checksum",
            canonical_url="https://public.invalid/a.zip.CHECKSUM",
            content_length=second_length,
        ),
    )


def _run_evidence_preflight(module: ModuleType, second_length: int) -> object:
    return module.run_evidence_based_disk_preflight(
        selected_sources=_exact_sources(module, second_length),
        expected_normalized_rows=10,
        expected_actor_evaluations=20,
        data_requirements_id="d" * 64,
        simulation_requirements_id="e" * 64,
        profile=_observation_profile(),
        current_free_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES + 100_000,
        minimum_free_after_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES,
    )


def test_evidence_preflight_exact_selected_lengths_change_the_estimate() -> None:
    module = _coverage_module()

    baseline = _run_evidence_preflight(module, 300)
    changed = _run_evidence_preflight(module, 350)

    assert baseline.exact_source_bytes == 400
    assert baseline.retained_market_state_bytes == 6_330
    assert baseline.market_bytes == 6_730
    assert baseline.trace_bytes == 120
    assert baseline.margin_adjusted_variable_bytes == 8_905
    assert baseline.fixed_metadata_and_comparison_bytes == 100
    assert baseline.working_bytes == 9_005
    assert baseline.required_free_bytes == 25_000_009_005
    assert baseline.projected_free_after_bytes == 25_000_090_995
    assert changed.exact_source_bytes == 450
    assert changed.working_bytes == 9_070
    assert changed.working_bytes > baseline.working_bytes


def test_evidence_preflight_reports_versioned_identities_and_exact_components() -> None:
    module = _coverage_module()

    result = _run_evidence_preflight(module, 300)
    serialized = result.to_dict()

    assert result.schema_version == "nt-v4-validation-disk-preflight/v2"
    assert result.formula_id == "nt-v4-evidence-storage-formula/v1"
    assert result.data_requirements_id == "d" * 64
    assert result.simulation_requirements_id == "e" * 64
    assert result.profile_id == "fixture-observation-v1"
    assert result.profile_canonical_sha256 == "a" * 64
    assert result.expected_normalized_rows == 10
    assert result.expected_actor_evaluations == 20
    assert result.retained_bytes_per_row == ExactRatio(211, 1)
    assert result.retained_materialization_count == 3
    assert result.canonical_trace_bytes_per_evaluation == ExactRatio(12, 1)
    assert result.trace_compression_ratio == ExactRatio(1, 2)
    assert result.planning_margin == ExactRatio(13, 10)
    assert result.variable_bytes == result.market_bytes + result.trace_bytes
    assert result.status is module.DiskPreflightStatus.PASS
    assert serialized["selected_sources"] == [
        item.to_dict() for item in result.selected_sources
    ]
    assert serialized["working_bytes"] == "9005"
    assert not hasattr(result, "staging_bytes")
    assert not hasattr(result, "final_generation_bytes")
    assert not hasattr(result, "simultaneous_peak_bytes")

    with pytest.raises(ValueError, match="working_bytes"):
        replace(result, working_bytes=result.working_bytes + 1)


def test_evidence_preflight_rejects_lower_floor_underflow_and_overflow() -> None:
    module = _coverage_module()
    common = {
        "expected_normalized_rows": 10,
        "expected_actor_evaluations": 20,
        "data_requirements_id": "d" * 64,
        "simulation_requirements_id": "e" * 64,
        "profile": _observation_profile(),
    }

    with pytest.raises(ValueError, match="inherited|floor"):
        module.run_evidence_based_disk_preflight(
            selected_sources=_exact_sources(module, 300),
            current_free_bytes=100_000,
            minimum_free_after_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES - 1,
            **common,
        )
    with pytest.raises(OverflowError, match="underflow"):
        module.run_evidence_based_disk_preflight(
            selected_sources=_exact_sources(module, 300),
            current_free_bytes=9_004,
            minimum_free_after_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES,
            **common,
        )
    with pytest.raises(OverflowError, match="overflow"):
        module.run_evidence_based_disk_preflight(
            selected_sources=(
                module.ExactSourceArtifact(
                    artifact_id="a",
                    canonical_url="https://public.invalid/a",
                    content_length=module.MAX_U64,
                ),
                module.ExactSourceArtifact(
                    artifact_id="b",
                    canonical_url="https://public.invalid/b",
                    content_length=1,
                ),
            ),
            current_free_bytes=module.MAX_U64,
            minimum_free_after_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES,
            **common,
        )


def test_evidence_preflight_passes_only_when_projected_free_preserves_floor() -> None:
    module = _coverage_module()

    with pytest.raises(module.InsufficientDiskSpaceError) as error:
        module.run_evidence_based_disk_preflight(
            selected_sources=_exact_sources(module, 300),
            expected_normalized_rows=10,
            expected_actor_evaluations=20,
            data_requirements_id="d" * 64,
            simulation_requirements_id="e" * 64,
            profile=_observation_profile(),
            current_free_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES + 9_004,
            minimum_free_after_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES,
        )

    result = error.value.result
    assert isinstance(result, module.EvidenceBasedDiskPreflightResult)
    assert result.status is module.DiskPreflightStatus.INSUFFICIENT
    assert result.working_bytes == 9_005
    assert result.required_free_bytes == 25_000_009_005
    assert result.projected_free_after_bytes == 24_999_999_999


def test_evidence_preflight_rejects_a_margin_below_one() -> None:
    module = _coverage_module()
    profile = replace(_observation_profile(), planning_margin=ExactRatio(1, 2))

    with pytest.raises(ValueError, match="planning margin|at least one"):
        module.run_evidence_based_disk_preflight(
            selected_sources=_exact_sources(module, 300),
            expected_normalized_rows=10,
            expected_actor_evaluations=20,
            data_requirements_id="d" * 64,
            simulation_requirements_id="e" * 64,
            profile=profile,
            current_free_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES + 100_000,
            minimum_free_after_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES,
        )


def test_frozen_observation_plan_is_gb_scale_not_the_cap_product() -> None:
    module = _coverage_module()
    result = module.run_evidence_based_disk_preflight(
        selected_sources=(
            module.ExactSourceArtifact(
                artifact_id="projected:zip",
                canonical_url="https://public.invalid/projected.zip",
                content_length=626_563_000,
            ),
            module.ExactSourceArtifact(
                artifact_id="projected:checksum",
                canonical_url="https://public.invalid/projected.zip.CHECKSUM",
                content_length=85,
            ),
        ),
        expected_normalized_rows=17_765_124,
        expected_actor_evaluations=16_398_564,
        data_requirements_id="d" * 64,
        simulation_requirements_id="e" * 64,
        profile=_frozen_observation_profile(),
        current_free_bytes=200_000_000_000,
        minimum_free_after_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES,
    )

    assert result.exact_source_bytes == 626_563_085
    assert result.retained_market_state_bytes == 11_245_323_492
    assert result.market_bytes == 11_871_886_577
    assert result.trace_bytes == 66_351_705_211
    assert result.margin_adjusted_variable_bytes == 101_690_669_325
    assert result.fixed_metadata_and_comparison_bytes == 50_410
    assert result.working_bytes == 101_690_719_735
    assert result.required_free_bytes == 126_690_719_735
    assert result.working_bytes < 1_000_000_000_000
    assert result.required_free_bytes != 616_384_854_063_232


def _reviewed_s11_adapter() -> object:
    from ntv4.validation.adapters import build_attested_adapter_registry

    repo = Path(__file__).resolve().parents[3]
    strategy_root = Path(
        "/home/neelesh/Nautilus_Strategies/.worktrees/nt-v4-m2b1-observer"
    )
    lock = yaml.safe_load(
        (repo / "config" / "v4" / "fleet.lock.yaml").read_text(encoding="utf-8")
    )
    target = lock["validation_targets"]["s11_ns4dca"]
    source_files = {
        record["path"]: (strategy_root / record["path"]).read_bytes()
        for record in target["component_files"].values()
    }
    registry = build_attested_adapter_registry(
        target=target,
        source_files=source_files,
    )
    source_lock = registry.resolve("s11_ns4dca/v1").source_lock
    adapter = registry.create(
        "s11_ns4dca/v1",
        expected_source_lock=source_lock,
    )
    adapter.validate_target_contract(target)
    return adapter


def test_six_calendar_month_estimate_is_derived_from_its_exact_utc_endpoints() -> None:
    module = _coverage_module()
    adapter = _reviewed_s11_adapter()
    requirements = adapter.data_requirements()
    contract_digests = adapter.contract_digests()
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end_exclusive = datetime(2025, 7, 1, tzinfo=timezone.utc)
    assert (end_exclusive.year, end_exclusive.month) == (
        start.year,
        start.month + 6,
    )
    window = end_exclusive - start
    window_ns = (
        window.days * 86_400 + window.seconds
    ) * 1_000_000_000 + window.microseconds * 1_000
    assert window_ns == 15_638_400_000_000_000

    stream_priorities = {
        item["stream_id"]: item["interval_priority"]
        for item in adapter.input_total_order_contract()["stream_order"]
    }
    actor_priority = max(stream_priorities.values())
    stream_counts = tuple(
        window_ns // int(stream.duration_ns) for stream in requirements.streams
    )
    expected_rows = sum(stream_counts)
    expected_evaluations = sum(
        count
        for stream, count in zip(requirements.streams, stream_counts, strict=True)
        if stream_priorities[stream.stream_id] == actor_priority
    )
    selector_keys = {
        selector.instrument_key for selector in requirements.instrument_selectors
    }
    assert {stream.instrument_key for stream in requirements.streams} == selector_keys
    assert all(
        sum(stream.instrument_key == key for stream in requirements.streams) == 2
        for key in selector_keys
    )
    assert len(requirements.streams) == 2 * len(requirements.instrument_selectors)
    assert sorted(set(stream_counts)) == [4_344, 52_128]
    assert expected_rows == 8_809_632
    assert expected_evaluations == 8_131_968

    projected_source_bytes = 313_281_543
    checksum_bytes = 85
    source_lengths = (projected_source_bytes - checksum_bytes, checksum_bytes)
    assert sum(source_lengths) == projected_source_bytes

    market = sum(source_lengths) + expected_rows * 211 * 3
    trace_numerator = expected_evaluations * 76_873 * 4_389
    trace_denominator = 2 * 41_693
    trace = (trace_numerator + trace_denominator - 1) // trace_denominator
    variable = market + trace
    margin_adjusted = (variable * 13 + 10 - 1) // 10
    expected_working = margin_adjusted + 50_410
    result = module.run_evidence_based_disk_preflight(
        selected_sources=(
            module.ExactSourceArtifact(
                artifact_id="pilot:zip",
                canonical_url="https://public.invalid/pilot.zip",
                content_length=source_lengths[0],
            ),
            module.ExactSourceArtifact(
                artifact_id="pilot:checksum",
                canonical_url="https://public.invalid/pilot.zip.CHECKSUM",
                content_length=source_lengths[1],
            ),
        ),
        expected_normalized_rows=expected_rows,
        expected_actor_evaluations=expected_evaluations,
        data_requirements_id=contract_digests["data_requirements_sha256"],
        simulation_requirements_id=contract_digests["simulation_requirements_sha256"],
        profile=_frozen_observation_profile(),
        current_free_bytes=expected_working + 25_000_000_001,
        minimum_free_after_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES,
    )

    assert result.data_requirements_id == contract_digests["data_requirements_sha256"]
    assert (
        result.simulation_requirements_id
        == contract_digests["simulation_requirements_sha256"]
    )
    assert result.expected_normalized_rows == expected_rows
    assert result.expected_actor_evaluations == expected_evaluations
    assert result.exact_source_bytes == 313_281_543
    assert result.retained_market_state_bytes == 5_576_497_056
    assert result.market_bytes == 5_889_778_599
    assert result.trace_bytes == trace
    assert trace == 32_903_487_374
    assert result.variable_bytes == 38_793_265_973
    assert result.margin_adjusted_variable_bytes == 50_431_245_765
    assert result.fixed_metadata_and_comparison_bytes == 50_410
    assert result.working_bytes == expected_working
    assert result.working_bytes == 50_431_296_175
    assert result.required_free_bytes == expected_working + 25_000_000_000
    assert result.required_free_bytes == 75_431_296_175
    assert result.projected_free_after_bytes == 25_000_000_001


def _coverage_module() -> ModuleType:
    try:
        return importlib.import_module("ntv4.validation.coverage")
    except ModuleNotFoundError as exc:
        pytest.fail(f"disk preflight module is not implemented: {exc}")


def _targets(module: ModuleType) -> tuple[object, ...]:
    return (
        module.RemoteArtifactEstimateTarget(
            artifact_id="month-a",
            canonical_url="https://public.invalid/a",
        ),
        module.RemoteArtifactEstimateTarget(
            artifact_id="month-b",
            canonical_url="https://public.invalid/b",
        ),
    )


def _policy(
    module: ModuleType,
    *,
    floor: int = INHERITED_MINIMUM_FREE_AFTER_BYTES,
) -> object:
    return module.DiskPreflightPolicy(
        source_expansion_numerator=3,
        source_expansion_denominator=1,
        catalog_expansion_numerator=2,
        catalog_expansion_denominator=1,
        receipt_and_inventory_bytes=100,
        staging_overhead_bytes=50,
        final_overhead_bytes=25,
        minimum_free_after_bytes=floor,
    )


def test_disk_preflight_injects_head_and_free_space_measurements_once() -> None:
    module = _coverage_module()
    lengths = {
        "https://public.invalid/a": 100,
        "https://public.invalid/b": 300,
    }
    head_calls: list[str] = []
    free_calls = 0

    def head_content_length(url: str) -> int | None:
        head_calls.append(url)
        return lengths[url]

    def current_free_bytes() -> int:
        nonlocal free_calls
        free_calls += 1
        return INHERITED_MINIMUM_FREE_AFTER_BYTES + 10_000

    result = module.run_disk_preflight(
        _targets(module),
        head_content_length=head_content_length,
        current_free_bytes=current_free_bytes,
        policy=_policy(module),
    )

    assert head_calls == [
        "https://public.invalid/a",
        "https://public.invalid/b",
    ]
    assert free_calls == 1
    assert result.status is module.DiskPreflightStatus.PASS


def test_disk_preflight_counts_conservative_expansion_and_simultaneous_copies() -> None:
    module = _coverage_module()
    lengths = {
        "https://public.invalid/a": 100,
        "https://public.invalid/b": 300,
    }

    result = module.run_disk_preflight(
        _targets(module),
        head_content_length=lengths.get,
        current_free_bytes=lambda: INHERITED_MINIMUM_FREE_AFTER_BYTES + 10_000,
        policy=_policy(module),
    )

    assert result.remote_source_bytes == 400
    assert result.expanded_working_bytes == 1_200
    assert result.catalog_bytes == 2_400
    assert result.receipt_and_inventory_bytes == 100
    assert result.staging_bytes == 4_150
    assert result.final_generation_bytes == 2_925
    assert result.simultaneous_peak_bytes == 7_075
    assert result.projected_free_after_bytes == (
        INHERITED_MINIMUM_FREE_AFTER_BYTES + 2_925
    )
    assert result.minimum_free_after_bytes == INHERITED_MINIMUM_FREE_AFTER_BYTES
    assert result.to_dict() == {
        "schema_version": "nt-v4-validation-disk-preflight/v1",
        "artifact_count": 2,
        "remote_source_bytes": "400",
        "expanded_working_bytes": "1200",
        "catalog_bytes": "2400",
        "receipt_and_inventory_bytes": "100",
        "staging_overhead_bytes": "50",
        "final_overhead_bytes": "25",
        "staging_bytes": "4150",
        "final_generation_bytes": "2925",
        "simultaneous_peak_bytes": "7075",
        "current_free_bytes": str(INHERITED_MINIMUM_FREE_AFTER_BYTES + 10_000),
        "minimum_free_after_bytes": str(INHERITED_MINIMUM_FREE_AFTER_BYTES),
        "projected_free_after_bytes": str(INHERITED_MINIMUM_FREE_AFTER_BYTES + 2_925),
        "status": "pass",
    }


@pytest.mark.parametrize("unknown", (None, 0, -1, True, "100"))
def test_disk_preflight_refuses_unknown_or_unusable_content_lengths(
    unknown: object,
) -> None:
    module = _coverage_module()

    with pytest.raises(module.UnknownContentLengthError, match="content length"):
        module.run_disk_preflight(
            _targets(module),
            head_content_length=lambda _url: unknown,
            current_free_bytes=lambda: INHERITED_MINIMUM_FREE_AFTER_BYTES + 10_000,
            policy=_policy(module),
        )


def test_disk_preflight_refuses_insufficient_space_and_retains_estimate() -> None:
    module = _coverage_module()
    lengths = {
        "https://public.invalid/a": 100,
        "https://public.invalid/b": 300,
    }

    with pytest.raises(module.InsufficientDiskSpaceError, match="floor") as error:
        module.run_disk_preflight(
            _targets(module),
            head_content_length=lengths.get,
            current_free_bytes=lambda: INHERITED_MINIMUM_FREE_AFTER_BYTES + 7_000,
            policy=_policy(module),
        )

    result = error.value.result
    assert result.status is module.DiskPreflightStatus.INSUFFICIENT
    assert result.simultaneous_peak_bytes == 7_075
    assert result.projected_free_after_bytes == (
        INHERITED_MINIMUM_FREE_AFTER_BYTES - 75
    )
    assert result.minimum_free_after_bytes == INHERITED_MINIMUM_FREE_AFTER_BYTES


def test_disk_preflight_floor_is_configurable_and_fail_closed() -> None:
    module = _coverage_module()
    lengths = {
        "https://public.invalid/a": 100,
        "https://public.invalid/b": 300,
    }

    passing = module.run_disk_preflight(
        _targets(module),
        head_content_length=lengths.get,
        current_free_bytes=lambda: INHERITED_MINIMUM_FREE_AFTER_BYTES + 10_000,
        policy=_policy(
            module,
            floor=INHERITED_MINIMUM_FREE_AFTER_BYTES + 2_900,
        ),
    )
    assert passing.projected_free_after_bytes == (
        INHERITED_MINIMUM_FREE_AFTER_BYTES + 2_925
    )

    with pytest.raises(module.InsufficientDiskSpaceError):
        module.run_disk_preflight(
            _targets(module),
            head_content_length=lengths.get,
            current_free_bytes=lambda: INHERITED_MINIMUM_FREE_AFTER_BYTES + 10_000,
            policy=_policy(
                module,
                floor=INHERITED_MINIMUM_FREE_AFTER_BYTES + 2_926,
            ),
        )


def test_disk_policy_never_lowers_the_inherited_floor() -> None:
    module = _coverage_module()

    assert (
        _policy(module).minimum_free_after_bytes == INHERITED_MINIMUM_FREE_AFTER_BYTES
    )
    assert (
        _policy(
            module,
            floor=INHERITED_MINIMUM_FREE_AFTER_BYTES + 1,
        ).minimum_free_after_bytes
        == INHERITED_MINIMUM_FREE_AFTER_BYTES + 1
    )
    with pytest.raises(ValueError, match="inherited|25|floor"):
        _policy(module, floor=INHERITED_MINIMUM_FREE_AFTER_BYTES - 1)


def test_disk_policy_requires_conservative_exact_integer_ratios() -> None:
    module = _coverage_module()

    with pytest.raises(ValueError, match="conservative"):
        module.DiskPreflightPolicy(
            source_expansion_numerator=1,
            source_expansion_denominator=2,
            catalog_expansion_numerator=1,
            catalog_expansion_denominator=1,
            receipt_and_inventory_bytes=100,
            staging_overhead_bytes=0,
            final_overhead_bytes=0,
            minimum_free_after_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES,
        )
    with pytest.raises(TypeError, match="integer"):
        module.DiskPreflightPolicy(
            source_expansion_numerator=3.0,
            source_expansion_denominator=1,
            catalog_expansion_numerator=1,
            catalog_expansion_denominator=1,
            receipt_and_inventory_bytes=100,
            staging_overhead_bytes=0,
            final_overhead_bytes=0,
            minimum_free_after_bytes=INHERITED_MINIMUM_FREE_AFTER_BYTES,
        )


def test_disk_preflight_rejects_duplicate_targets_before_any_measurement() -> None:
    module = _coverage_module()
    calls = 0
    target = module.RemoteArtifactEstimateTarget(
        artifact_id="same",
        canonical_url="https://public.invalid/same",
    )

    def head_content_length(_url: str) -> int:
        nonlocal calls
        calls += 1
        return 100

    with pytest.raises(ValueError, match="duplicate"):
        module.run_disk_preflight(
            (target, target),
            head_content_length=head_content_length,
            current_free_bytes=lambda: INHERITED_MINIMUM_FREE_AFTER_BYTES + 10_000,
            policy=_policy(module),
        )
    assert calls == 0


def test_disk_preflight_result_rejects_inconsistent_peak_arithmetic() -> None:
    module = _coverage_module()
    lengths = {
        "https://public.invalid/a": 100,
        "https://public.invalid/b": 300,
    }
    result = module.run_disk_preflight(
        _targets(module),
        head_content_length=lengths.get,
        current_free_bytes=lambda: INHERITED_MINIMUM_FREE_AFTER_BYTES + 10_000,
        policy=_policy(module),
    )

    with pytest.raises(ValueError, match="simultaneous|arithmetic"):
        replace(result, simultaneous_peak_bytes=1)
    with pytest.raises(ValueError, match="status|floor"):
        replace(result, status=module.DiskPreflightStatus.INSUFFICIENT)
    with pytest.raises(ValueError, match="minimum_free_after_bytes|positive"):
        replace(result, minimum_free_after_bytes=0)


def test_disk_preflight_uses_one_immutable_target_snapshot() -> None:
    module = _coverage_module()
    targets = list(_targets(module))
    original = tuple(targets)
    unexpected = module.RemoteArtifactEstimateTarget(
        artifact_id="unexpected",
        canonical_url="https://public.invalid/unexpected",
    )
    lengths = {
        "https://public.invalid/a": 100,
        "https://public.invalid/b": 300,
        "https://public.invalid/unexpected": 900,
    }
    calls: list[str] = []

    def mutating_head(url: str) -> int:
        calls.append(url)
        if len(calls) == 1:
            targets.pop()
            targets.append(unexpected)
            targets.reverse()
        return lengths[url]

    result = module.run_disk_preflight(
        targets,
        head_content_length=mutating_head,
        current_free_bytes=lambda: INHERITED_MINIMUM_FREE_AFTER_BYTES + 10_000,
        policy=_policy(module),
    )

    assert calls == [target.canonical_url for target in original]
    assert result.artifact_count == len(original)
    assert result.remote_source_bytes == 400


@pytest.mark.parametrize("mutation_point", ("head", "free"))
def test_disk_preflight_snapshots_target_and_policy_primitives_before_callbacks(
    mutation_point: str,
) -> None:
    module = _coverage_module()
    targets = list(_targets(module))
    policy = _policy(module)
    lengths = {
        "https://public.invalid/a": 100,
        "https://public.invalid/b": 300,
        "https://public.invalid/mutated": 900,
    }
    calls: list[str] = []
    mutated = False

    def mutate_inputs() -> None:
        nonlocal mutated
        if mutated:
            return
        mutated = True
        object.__setattr__(targets[1], "artifact_id", "mutated")
        object.__setattr__(
            targets[1],
            "canonical_url",
            "https://public.invalid/mutated",
        )
        object.__setattr__(policy, "source_expansion_numerator", 9)
        object.__setattr__(policy, "catalog_expansion_numerator", 9)
        object.__setattr__(policy, "receipt_and_inventory_bytes", 999)
        object.__setattr__(policy, "staging_overhead_bytes", 999)
        object.__setattr__(policy, "final_overhead_bytes", 999)
        object.__setattr__(
            policy,
            "minimum_free_after_bytes",
            INHERITED_MINIMUM_FREE_AFTER_BYTES + 50_000,
        )

    def head_content_length(url: str) -> int:
        calls.append(url)
        if mutation_point == "head":
            mutate_inputs()
        return lengths[url]

    def current_free_bytes() -> int:
        if mutation_point == "free":
            mutate_inputs()
        return INHERITED_MINIMUM_FREE_AFTER_BYTES + 10_000

    result = module.run_disk_preflight(
        targets,
        head_content_length=head_content_length,
        current_free_bytes=current_free_bytes,
        policy=policy,
    )

    assert calls == [
        "https://public.invalid/a",
        "https://public.invalid/b",
    ]
    assert result.remote_source_bytes == 400
    assert result.expanded_working_bytes == 1_200
    assert result.catalog_bytes == 2_400
    assert result.receipt_and_inventory_bytes == 100
    assert result.staging_overhead_bytes == 50
    assert result.final_overhead_bytes == 25
    assert result.minimum_free_after_bytes == INHERITED_MINIMUM_FREE_AFTER_BYTES


@pytest.mark.parametrize("dependency", ("head", "free"))
def test_disk_preflight_wraps_ordinary_measurement_failures_with_cause(
    dependency: str,
) -> None:
    module = _coverage_module()

    class MeasurementFailure(Exception):
        pass

    failure = MeasurementFailure(f"{dependency} unavailable")

    def failing_head(_url: str) -> int:
        if dependency == "head":
            raise failure
        return 100

    def failing_free() -> int:
        if dependency == "free":
            raise failure
        return INHERITED_MINIMUM_FREE_AFTER_BYTES + 10_000

    with pytest.raises(module.DiskMeasurementError) as error:
        module.run_disk_preflight(
            _targets(module),
            head_content_length=failing_head,
            current_free_bytes=failing_free,
            policy=_policy(module),
        )

    assert isinstance(error.value, module.DiskPreflightError)
    assert error.value.__cause__ is failure
    assert error.value.dependency == dependency


@pytest.mark.parametrize("dependency", ("head", "free"))
def test_disk_preflight_does_not_wrap_base_exceptions(dependency: str) -> None:
    module = _coverage_module()

    class StopMeasurement(BaseException):
        pass

    failure = StopMeasurement(dependency)

    def failing_head(_url: str) -> int:
        if dependency == "head":
            raise failure
        return 100

    def failing_free() -> int:
        if dependency == "free":
            raise failure
        return INHERITED_MINIMUM_FREE_AFTER_BYTES + 10_000

    with pytest.raises(StopMeasurement) as error:
        module.run_disk_preflight(
            _targets(module),
            head_content_length=failing_head,
            current_free_bytes=failing_free,
            policy=_policy(module),
        )

    assert error.value is failure
