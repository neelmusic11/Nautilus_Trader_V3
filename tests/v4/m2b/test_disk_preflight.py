from __future__ import annotations

from dataclasses import replace
import importlib
from types import ModuleType

import pytest


INHERITED_MINIMUM_FREE_AFTER_BYTES = 25_000_000_000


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
