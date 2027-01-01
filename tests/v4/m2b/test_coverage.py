from __future__ import annotations

from dataclasses import replace
import importlib
from pathlib import Path
from types import ModuleType

import pytest


NS_PER_SECOND = 1_000_000_000
MAX_JSON_COUNT = (1 << 53) - 1
SHA_A = "a" * 64
SHA_B = "b" * 64


class TextSubclass(str):
    pass


def _coverage_module() -> ModuleType:
    try:
        return importlib.import_module("ntv4.validation.coverage")
    except ModuleNotFoundError as exc:
        pytest.fail(f"exact coverage module is not implemented: {exc}")


def _resource_budget(module: ModuleType) -> object:
    return module.CoverageResourceBudget(
        maximum_expected_slots=10_000,
        maximum_source_observations=10_000,
        maximum_materialized_slots=20_000,
    )


def _assess_exact_coverage(module: ModuleType, **kwargs: object) -> object:
    return module.assess_exact_coverage(
        resource_budget=_resource_budget(module),
        **kwargs,
    )


def _window_module() -> ModuleType:
    try:
        return importlib.import_module("ntv4.validation.window")
    except ModuleNotFoundError as exc:
        pytest.fail(f"resolved window module is not implemented: {exc}")


def _ns(timestamp: str) -> int:
    return _window_module().rfc3339_utc_to_ns(timestamp)


def _resolved_window(
    *,
    start: str = "2026-01-01T00:00:00Z",
    end_exclusive: str = "2026-01-01T01:00:00Z",
    resolution_time: str = "2026-01-02T00:00:00Z",
    cutoff_alignment_ns: int = 900 * NS_PER_SECOND,
    settle_buffer_seconds: int = 0,
) -> object:
    module = _window_module()
    resolution_ns = _ns(resolution_time)
    return module.ResolvedWindow(
        schema_version=module.RESOLVED_WINDOW_SCHEMA_VERSION,
        mode=module.WindowMode.EXPLICIT,
        start_utc=start,
        end_exclusive_utc=end_exclusive,
        start_ns=str(_ns(start)),
        end_exclusive_ns=str(_ns(end_exclusive)),
        resolution_time_utc=resolution_time,
        resolution_time_ns=str(resolution_ns),
        settle_buffer_seconds=settle_buffer_seconds,
        settled_through_ns=str(resolution_ns - (settle_buffer_seconds * NS_PER_SECOND)),
        cutoff_alignment_ns=str(cutoff_alignment_ns),
        lookback=None,
    )


def _observation(
    open_ns: int,
    *,
    digest: str = SHA_A,
    source: str = "archive-a",
    repaired: bool = False,
) -> object:
    module = _coverage_module()
    return module.BarObservation(
        source_open_ns=str(open_ns),
        logical_payload_sha256=digest,
        source_artifact_id=source,
        repaired=repaired,
    )


def _assert_first_public_error_context(
    error: BaseException,
    *,
    first_public_open_ns: str,
    window_start_ns: str,
    window_end_exclusive_ns: str,
    expected_first_open_ns: str | None,
    expected_last_open_ns: str | None,
    expected_count: int,
    conflicting_source_open_ns: str | None = None,
    conflicting_source_artifact_id: str | None = None,
    conflicting_logical_payload_sha256: str | None = None,
) -> None:
    context = error.context
    assert context.to_dict() == {
        "stream_id": "asset_bars",
        "instrument_id": "ASSET.XEUR",
        "duration_ns": str(900 * NS_PER_SECOND),
        "first_public_open_ns": first_public_open_ns,
        "evidence_id": "first-public-response:asset-bars",
        "response_sha256": SHA_B,
        "window_start_ns": window_start_ns,
        "window_end_exclusive_ns": window_end_exclusive_ns,
        "expected_first_open_ns": expected_first_open_ns,
        "expected_last_open_ns": expected_last_open_ns,
        "expected_count": expected_count,
        "conflicting_source_open_ns": conflicting_source_open_ns,
        "conflicting_source_artifact_id": conflicting_source_artifact_id,
        "conflicting_logical_payload_sha256": (conflicting_logical_payload_sha256),
    }


def test_expected_slot_math_uses_utc_ceil_and_whole_bar_containment_for_15m() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    start = _ns("2026-01-01T00:07:00Z")
    end = _ns("2026-01-01T01:02:00Z")

    expected = module.expected_slot_bounds(
        start_ns=str(start),
        end_exclusive_ns=str(end),
        duration_ns=str(duration),
    )

    assert expected.first_open_ns == str(_ns("2026-01-01T00:15:00Z"))
    assert expected.last_open_ns == str(_ns("2026-01-01T00:45:00Z"))
    assert expected.count == 3
    assert tuple(expected.iter_open_times_ns()) == (
        str(_ns("2026-01-01T00:15:00Z")),
        str(_ns("2026-01-01T00:30:00Z")),
        str(_ns("2026-01-01T00:45:00Z")),
    )


def test_expected_slot_math_supports_an_arbitrary_seven_minute_duration() -> None:
    module = _coverage_module()
    duration = 420 * NS_PER_SECOND
    start = 60 * NS_PER_SECOND
    end = 32 * 60 * NS_PER_SECOND

    expected = module.expected_slot_bounds(
        start_ns=str(start),
        end_exclusive_ns=str(end),
        duration_ns=str(duration),
    )

    assert expected.first_open_ns == str(7 * 60 * NS_PER_SECOND)
    assert expected.last_open_ns == str(21 * 60 * NS_PER_SECOND)
    assert expected.count == 3


def test_expected_slot_math_reports_an_exact_empty_set() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND

    expected = module.expected_slot_bounds(
        start_ns=str(10 * NS_PER_SECOND),
        end_exclusive_ns=str(100 * NS_PER_SECOND),
        duration_ns=str(duration),
    )

    assert expected.first_open_ns is None
    assert expected.last_open_ns is None
    assert expected.count == 0
    assert tuple(expected.iter_open_times_ns()) == ()


def test_expected_slot_bounds_constructor_rejects_a_canonical_subset() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    start = _ns("2026-01-01T00:07:00Z")
    end = _ns("2026-01-01T01:02:00Z")
    canonical = module.expected_slot_bounds(
        start_ns=str(start),
        end_exclusive_ns=str(end),
        duration_ns=str(duration),
    )

    with pytest.raises(ValueError, match="canonical|complete|expected"):
        replace(
            canonical,
            first_open_ns=str(_ns("2026-01-01T00:30:00Z")),
            count=2,
        )

    if canonical.first_open_ns is None or canonical.last_open_ns is None:
        raise AssertionError("fixture unexpectedly produced empty expected slots")
    for field_name, value in (
        ("first_open_ns", canonical.first_open_ns),
        ("last_open_ns", canonical.last_open_ns),
    ):
        with pytest.raises((TypeError, ValueError), match=field_name):
            replace(canonical, **{field_name: TextSubclass(value)})


def test_coverage_streams_expected_slots_without_eager_tuple_population(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _coverage_module()
    window_module = _window_module()
    duration = 60 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    slot_count = 4_096
    end_exclusive = window_module.ns_to_rfc3339_utc(first + (slot_count * duration))
    window = _resolved_window(
        end_exclusive=end_exclusive,
        resolution_time="2026-01-10T00:00:00Z",
        cutoff_alignment_ns=duration,
    )
    expected = module.expected_slot_bounds(
        start_ns=str(first),
        end_exclusive_ns=str(first + (slot_count * duration)),
        duration_ns=str(duration),
    )
    iterator = expected.iter_open_times_ns()
    assert iter(iterator) is iterator

    def forbid_eager_population(_self: object) -> tuple[str, ...]:
        raise AssertionError("eager expected-slot tuple population is forbidden")

    monkeypatch.setattr(
        module.ExpectedSlotBounds,
        "open_times_ns",
        forbid_eager_population,
        raising=False,
    )
    result = _assess_exact_coverage(
        module,
        stream_id="minute_bars",
        instrument_id="ASSET.XEUR",
        window=window,
        duration_ns=str(duration),
        observations=tuple(
            _observation(first + (index * duration), source=f"source-{index}")
            for index in range(slot_count)
        ),
    )

    assert result.status is module.CoverageStatus.QUALIFIED
    assert result.expected_count == slot_count
    assert result.missing_open_ns == ()


def test_one_second_calendar_year_refuses_before_expected_slot_enumeration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _coverage_module()
    duration = NS_PER_SECOND
    window = _resolved_window(
        start="2025-01-01T00:00:00Z",
        end_exclusive="2026-01-01T00:00:00Z",
        resolution_time="2026-01-02T00:00:00Z",
        cutoff_alignment_ns=duration,
    )

    def forbid_enumeration(_self: object):
        raise AssertionError("resource refusal must precede slot enumeration")

    monkeypatch.setattr(
        module.ExpectedSlotBounds,
        "iter_open_times_ns",
        forbid_enumeration,
    )
    budget = module.CoverageResourceBudget(
        maximum_expected_slots=1_000_000,
        maximum_source_observations=10,
        maximum_materialized_slots=1_000_010,
    )

    with pytest.raises(module.CoverageResourceLimitError) as error:
        module.assess_exact_coverage(
            stream_id="second_bars",
            instrument_id="ASSET.XEUR",
            window=window,
            duration_ns=str(duration),
            observations=(),
            resource_budget=budget,
        )

    assert isinstance(error.value, module.CoverageError)
    assert error.value.resource == "expected_slots"
    assert error.value.required == 31_536_000
    assert error.value.limit == 1_000_000
    assert error.value.context.to_dict() == {
        "stream_id": "second_bars",
        "instrument_id": "ASSET.XEUR",
        "duration_ns": str(duration),
        "window_start_ns": str(_ns("2025-01-01T00:00:00Z")),
        "window_end_exclusive_ns": str(_ns("2026-01-01T00:00:00Z")),
        "resource": "expected_slots",
        "required": "31536000",
        "limit": 1_000_000,
    }


@pytest.mark.parametrize(
    ("expected_limit", "source_limit", "materialized_limit", "resource"),
    (
        (3, 4, 8, "expected_slots"),
        (4, 3, 8, "source_observations"),
        (4, 4, 7, "materialized_slots"),
    ),
)
def test_coverage_resource_budget_is_configurable_and_fail_closed(
    expected_limit: int,
    source_limit: int,
    materialized_limit: int,
    resource: str,
) -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    observations = tuple(
        _observation(first + (index * duration), source=f"source-{index}")
        for index in range(4)
    )

    with pytest.raises(module.CoverageResourceLimitError) as error:
        module.assess_exact_coverage(
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=_resolved_window(),
            duration_ns=str(duration),
            observations=observations,
            resource_budget=module.CoverageResourceBudget(
                maximum_expected_slots=expected_limit,
                maximum_source_observations=source_limit,
                maximum_materialized_slots=materialized_limit,
            ),
        )
    assert error.value.resource == resource
    assert error.value.context.to_dict() == {
        "stream_id": "asset_bars",
        "instrument_id": "ASSET.XEUR",
        "duration_ns": str(duration),
        "window_start_ns": str(first),
        "window_end_exclusive_ns": str(_ns("2026-01-01T01:00:00Z")),
        "resource": resource,
        "required": "4" if resource != "materialized_slots" else "8",
        "limit": {
            "expected_slots": expected_limit,
            "source_observations": source_limit,
            "materialized_slots": materialized_limit,
        }[resource],
    }

    qualified = module.assess_exact_coverage(
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=_resolved_window(),
        duration_ns=str(duration),
        observations=observations,
        resource_budget=module.CoverageResourceBudget(
            maximum_expected_slots=4,
            maximum_source_observations=4,
            maximum_materialized_slots=8,
        ),
    )
    assert qualified.status is module.CoverageStatus.QUALIFIED


def test_materialized_budget_error_precedes_ijson_count_validation() -> None:
    module = _coverage_module()
    window_module = _window_module()
    end_exclusive = window_module.ns_to_rfc3339_utc(MAX_JSON_COUNT)
    window = _resolved_window(
        start="1970-01-01T00:00:00Z",
        end_exclusive=end_exclusive,
        cutoff_alignment_ns=1,
    )

    with pytest.raises(module.CoverageResourceLimitError) as error:
        module.assess_exact_coverage(
            stream_id="nanosecond_bars",
            instrument_id="ASSET.XEUR",
            window=window,
            duration_ns="1",
            observations=(_observation(0, source="one-row"),),
            resource_budget=module.CoverageResourceBudget(
                maximum_expected_slots=MAX_JSON_COUNT,
                maximum_source_observations=1,
                maximum_materialized_slots=MAX_JSON_COUNT,
            ),
        )

    assert error.value.resource == "materialized_slots"
    assert error.value.required == MAX_JSON_COUNT + 1
    assert error.value.limit == MAX_JSON_COUNT
    assert error.value.context.to_dict() == {
        "stream_id": "nanosecond_bars",
        "instrument_id": "ASSET.XEUR",
        "duration_ns": "1",
        "window_start_ns": "0",
        "window_end_exclusive_ns": str(MAX_JSON_COUNT),
        "resource": "materialized_slots",
        "required": str(MAX_JSON_COUNT + 1),
        "limit": MAX_JSON_COUNT,
    }


def test_expected_slot_budget_error_precedes_ijson_count_validation() -> None:
    module = _coverage_module()
    window_module = _window_module()
    required = MAX_JSON_COUNT + 1
    window = _resolved_window(
        start="1970-01-01T00:00:00Z",
        end_exclusive=window_module.ns_to_rfc3339_utc(required),
        cutoff_alignment_ns=1,
    )

    with pytest.raises(module.CoverageResourceLimitError) as error:
        module.assess_exact_coverage(
            stream_id="nanosecond_bars",
            instrument_id="ASSET.XEUR",
            window=window,
            duration_ns="1",
            observations=(),
            resource_budget=module.CoverageResourceBudget(
                maximum_expected_slots=MAX_JSON_COUNT,
                maximum_source_observations=0,
                maximum_materialized_slots=MAX_JSON_COUNT,
            ),
        )

    assert error.value.resource == "expected_slots"
    assert error.value.required == required
    assert error.value.limit == MAX_JSON_COUNT
    assert error.value.context.to_dict() == {
        "stream_id": "nanosecond_bars",
        "instrument_id": "ASSET.XEUR",
        "duration_ns": "1",
        "window_start_ns": "0",
        "window_end_exclusive_ns": str(required),
        "resource": "expected_slots",
        "required": str(required),
        "limit": MAX_JSON_COUNT,
    }


def test_assessment_revalidates_resolved_window_primitives() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    window = _resolved_window(
        resolution_time="2026-01-01T00:10:00Z",
        cutoff_alignment_ns=duration,
    )
    object.__setattr__(window, "settled_through_ns", window.end_exclusive_ns)

    with pytest.raises(ValueError, match="settled_through_ns|settled|buffer"):
        _assess_exact_coverage(
            module,
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=window,
            duration_ns=str(duration),
            observations=tuple(
                _observation(first + (index * duration), source=f"source-{index}")
                for index in range(4)
            ),
        )


def test_assessment_revalidates_bar_observation_primitives() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    forged = _observation(first, source="forged-repair")
    object.__setattr__(forged, "repaired", "yes")

    with pytest.raises(TypeError, match="repaired|boolean"):
        _assess_exact_coverage(
            module,
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=_resolved_window(),
            duration_ns=str(duration),
            observations=(
                forged,
                *(
                    _observation(
                        first + (index * duration),
                        source=f"source-{index}",
                    )
                    for index in range(1, 4)
                ),
            ),
        )


def test_assessment_revalidates_coverage_resource_budget_primitives() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    budget = _resource_budget(module)
    object.__setattr__(
        budget,
        "maximum_expected_slots",
        MAX_JSON_COUNT + 1,
    )

    with pytest.raises((TypeError, ValueError), match="JSON count|range"):
        module.assess_exact_coverage(
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=_resolved_window(),
            duration_ns=str(duration),
            observations=tuple(
                _observation(first + (index * duration), source=f"source-{index}")
                for index in range(4)
            ),
            resource_budget=budget,
        )


def test_coverage_deduplicates_identical_rows_and_rejects_conflicts() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    observations = (
        _observation(first, source="monthly"),
        _observation(first, source="daily"),
        _observation(first + duration, source="rest", repaired=True),
        _observation(first + (2 * duration), source="monthly"),
        _observation(first + (3 * duration), source="monthly"),
    )

    result = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=_resolved_window(),
        duration_ns=str(duration),
        observations=observations,
    )

    assert result.status is module.CoverageStatus.QUALIFIED
    assert result.observed_count == 4
    assert result.identical_overlap_count == 1
    assert result.identical_overlap_evidence == (
        module.IdenticalOverlapEvidence(
            source_open_ns=str(first),
            logical_payload_sha256=SHA_A,
            source_artifact_ids=("daily", "monthly"),
        ),
    )
    assert result.observation_evidence[:2] == (
        module.CanonicalObservationEvidence(
            source_open_ns=str(first),
            logical_payload_sha256=SHA_A,
            source_artifact_ids=("daily", "monthly"),
            repaired_source_artifact_ids=(),
        ),
        module.CanonicalObservationEvidence(
            source_open_ns=str(first + duration),
            logical_payload_sha256=SHA_A,
            source_artifact_ids=("rest",),
            repaired_source_artifact_ids=("rest",),
        ),
    )
    assert result.repaired_count == 1
    assert result.repaired_open_ns == (str(first + duration),)

    conflicting = observations + (_observation(first, digest=SHA_B, source="conflict"),)
    with pytest.raises(
        module.ConflictingDuplicateError,
        match="conflicting",
    ) as error:
        _assess_exact_coverage(
            module,
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=_resolved_window(),
            duration_ns=str(duration),
            observations=conflicting,
        )
    context = error.value.context
    assert context.stream_id == "asset_bars"
    assert context.instrument_id == "ASSET.XEUR"
    assert context.duration_ns == str(duration)
    assert context.source_open_ns == str(first)
    assert context.source_close_ns == str(first + duration)
    assert context.source_artifact_ids == ("monthly", "conflict")
    assert context.logical_payload_sha256 == (SHA_A, SHA_B)
    assert context.expected_window_start_ns == str(first)
    assert context.expected_window_end_exclusive_ns == str(_ns("2026-01-01T01:00:00Z"))


def test_same_artifact_repeated_rows_do_not_qualify_as_cross_source_overlap() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")

    with pytest.raises(module.CoverageError, match="artifact|source") as error:
        _assess_exact_coverage(
            module,
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=_resolved_window(),
            duration_ns=str(duration),
            observations=(
                _observation(first, source="other-artifact"),
                _observation(first, source="same-artifact"),
                _observation(first, source="same-artifact"),
            ),
        )

    assert error.value.context.source_artifact_ids == (
        "same-artifact",
        "same-artifact",
    )
    assert error.value.context.logical_payload_sha256 == (SHA_A, SHA_A)


def test_overlap_and_repair_claims_are_bound_to_canonical_observation_evidence() -> (
    None
):
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    result = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=_resolved_window(),
        duration_ns=str(duration),
        observations=(
            _observation(first, source="archive-a"),
            _observation(first, source="archive-b"),
            _observation(first + duration, source="repair", repaired=True),
            _observation(first + (2 * duration), source="archive-c"),
            _observation(first + (3 * duration), source="archive-d"),
        ),
    )
    overlap = result.identical_overlap_evidence[0]

    with pytest.raises(ValueError, match="overlap|observation"):
        replace(
            result,
            identical_overlap_evidence=(
                replace(overlap, logical_payload_sha256=SHA_B),
            ),
        )
    with pytest.raises(ValueError, match="overlap|observation"):
        replace(
            result,
            identical_overlap_evidence=(
                replace(
                    overlap,
                    source_artifact_ids=("forged-a", "forged-b"),
                ),
            ),
        )
    with pytest.raises(ValueError, match="repaired|observation"):
        replace(result, repaired_open_ns=(str(first),))

    with pytest.raises(ValueError, match="unique|duplicate|artifact"):
        module.IdenticalOverlapEvidence(
            source_open_ns=str(first),
            logical_payload_sha256=SHA_A,
            source_artifact_ids=("same-artifact", "same-artifact"),
        )


def test_missing_leading_slots_fail_without_first_public_bar_evidence() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    observations = tuple(
        _observation(first + (index * duration), source=f"source-{index}")
        for index in (2, 3)
    )

    result = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=_resolved_window(),
        duration_ns=str(duration),
        observations=observations,
    )

    assert result.status is module.CoverageStatus.INCOMPLETE
    assert result.missing_open_ns == (str(first), str(first + duration))
    assert result.missing_count == 2
    assert result.pre_listing_count == 0
    with pytest.raises(module.IncompleteCoverageError, match="missing") as error:
        result.require_qualified()
    assert error.value.result is result


def test_first_public_bar_evidence_classifies_only_leading_slots_as_pre_listing() -> (
    None
):
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    public_first = first + (2 * duration)
    evidence = module.FirstPublicBarEvidence(
        first_public_open_ns=str(public_first),
        evidence_id="first-public-response:asset-bars",
        response_sha256=SHA_B,
    )
    observations = tuple(
        _observation(first + (index * duration), source=f"source-{index}")
        for index in (2, 3)
    )

    result = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=_resolved_window(),
        duration_ns=str(duration),
        observations=observations,
        first_public_bar_evidence=evidence,
    )

    assert result.status is module.CoverageStatus.QUALIFIED
    assert result.expected_first_open_ns == str(public_first)
    assert result.expected_count == 2
    assert result.pre_listing_count == 2
    assert result.first_public_open_ns == str(public_first)
    assert result.pre_listing_first_open_ns == str(first)
    assert result.pre_listing_last_open_ns == str(first + duration)
    assert result.pre_listing_evidence_id == evidence.evidence_id
    assert result.pre_listing_response_sha256 == evidence.response_sha256
    assert result.require_qualified() is result

    interior_missing = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=_resolved_window(),
        duration_ns=str(duration),
        observations=(observations[-1],),
        first_public_bar_evidence=evidence,
    )
    assert interior_missing.status is module.CoverageStatus.INCOMPLETE
    assert interior_missing.missing_open_ns == (str(public_first),)


def test_pre_listing_can_exhaust_expected_slots_at_a_partial_window_tail() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    public_first = _ns("2026-01-01T00:45:00Z")
    window = _resolved_window(
        end_exclusive="2026-01-01T00:50:00Z",
        cutoff_alignment_ns=300 * NS_PER_SECOND,
    )

    result = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=window,
        duration_ns=str(duration),
        observations=(),
        first_public_bar_evidence=module.FirstPublicBarEvidence(
            first_public_open_ns=str(public_first),
            evidence_id="first-public-response:asset-bars",
            response_sha256=SHA_B,
        ),
    )

    assert result.status is module.CoverageStatus.QUALIFIED
    assert result.expected_count == 0
    assert result.pre_listing_count == 3
    assert result.first_public_open_ns == str(public_first)
    assert result.pre_listing_first_open_ns == str(first)
    assert result.pre_listing_last_open_ns == str(first + (2 * duration))


def test_pre_listing_evidence_must_be_aligned_and_bound_to_response_bytes() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")

    evidence = module.FirstPublicBarEvidence(
        first_public_open_ns=str(first + 1),
        evidence_id="first-public-response:asset-bars",
        response_sha256=SHA_B,
    )
    with pytest.raises(
        module.FirstPublicEvidenceError,
        match="aligned",
    ) as error:
        _assess_exact_coverage(
            module,
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=_resolved_window(),
            duration_ns=str(duration),
            observations=(),
            first_public_bar_evidence=evidence,
        )
    _assert_first_public_error_context(
        error.value,
        first_public_open_ns=evidence.first_public_open_ns,
        window_start_ns=str(first),
        window_end_exclusive_ns=str(_ns("2026-01-01T01:00:00Z")),
        expected_first_open_ns=str(first),
        expected_last_open_ns=str(first + (3 * duration)),
        expected_count=4,
    )

    with pytest.raises(ValueError, match="response_sha256"):
        module.FirstPublicBarEvidence(
            first_public_open_ns=str(first),
            evidence_id="first-public-response:asset-bars",
            response_sha256="not-a-digest",
        )


def test_first_public_evidence_before_first_expected_slot_leaves_slots_unchanged() -> (
    None
):
    module = _coverage_module()
    window_module = _window_module()
    duration = 10
    window = _resolved_window(
        start=window_module.ns_to_rfc3339_utc(1),
        end_exclusive=window_module.ns_to_rfc3339_utc(31),
        cutoff_alignment_ns=1,
    )
    evidence = module.FirstPublicBarEvidence(
        first_public_open_ns="0",
        evidence_id="first-public-response:asset-bars",
        response_sha256=SHA_B,
    )

    result = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=window,
        duration_ns=str(duration),
        observations=(
            _observation(10, source="first"),
            _observation(20, source="second"),
        ),
        first_public_bar_evidence=evidence,
    )

    assert result.status is module.CoverageStatus.QUALIFIED
    assert result.expected_first_open_ns == "10"
    assert result.expected_last_open_ns == "20"
    assert result.expected_count == 2
    assert result.pre_listing_count == 0
    assert result.first_public_open_ns is None
    assert result.missing_open_ns == ()


def test_first_public_evidence_after_expected_range_is_rejected() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    evidence = module.FirstPublicBarEvidence(
        first_public_open_ns=str(_ns("2026-01-01T01:15:00Z")),
        evidence_id="first-public-response:asset-bars",
        response_sha256=SHA_B,
    )

    with pytest.raises(
        module.FirstPublicEvidenceError,
        match="outside|after|expected",
    ) as error:
        _assess_exact_coverage(
            module,
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=_resolved_window(),
            duration_ns=str(duration),
            observations=(),
            first_public_bar_evidence=evidence,
        )
    _assert_first_public_error_context(
        error.value,
        first_public_open_ns=evidence.first_public_open_ns,
        window_start_ns=str(first),
        window_end_exclusive_ns=str(_ns("2026-01-01T01:00:00Z")),
        expected_first_open_ns=str(first),
        expected_last_open_ns=str(first + (3 * duration)),
        expected_count=4,
    )


def test_first_public_evidence_is_rejected_when_expected_set_is_empty() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    window = _resolved_window(
        start="2026-01-01T00:00:10Z",
        end_exclusive="2026-01-01T00:01:40Z",
        cutoff_alignment_ns=10 * NS_PER_SECOND,
    )

    evidence = module.FirstPublicBarEvidence(
        first_public_open_ns="0",
        evidence_id="first-public-response:asset-bars",
        response_sha256=SHA_B,
    )
    with pytest.raises(
        module.FirstPublicEvidenceError,
        match="empty expected|no expected",
    ) as error:
        _assess_exact_coverage(
            module,
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=window,
            duration_ns=str(duration),
            observations=(),
            first_public_bar_evidence=evidence,
        )
    _assert_first_public_error_context(
        error.value,
        first_public_open_ns="0",
        window_start_ns=str(_ns("2026-01-01T00:00:10Z")),
        window_end_exclusive_ns=str(_ns("2026-01-01T00:01:40Z")),
        expected_first_open_ns=None,
        expected_last_open_ns=None,
        expected_count=0,
    )


def test_first_public_evidence_contradiction_has_assertion_and_source_context() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    public_first = first + (2 * duration)
    evidence = module.FirstPublicBarEvidence(
        first_public_open_ns=str(public_first),
        evidence_id="first-public-response:asset-bars",
        response_sha256=SHA_B,
    )
    conflicting = _observation(first, source="contradicting-source")

    with pytest.raises(
        module.FirstPublicEvidenceError,
        match="contradicts|first-public",
    ) as error:
        _assess_exact_coverage(
            module,
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=_resolved_window(),
            duration_ns=str(duration),
            observations=(conflicting,),
            first_public_bar_evidence=evidence,
        )
    _assert_first_public_error_context(
        error.value,
        first_public_open_ns=str(public_first),
        window_start_ns=str(first),
        window_end_exclusive_ns=str(_ns("2026-01-01T01:00:00Z")),
        expected_first_open_ns=str(first),
        expected_last_open_ns=str(first + (3 * duration)),
        expected_count=4,
        conflicting_source_open_ns=str(first),
        conflicting_source_artifact_id="contradicting-source",
        conflicting_logical_payload_sha256=SHA_A,
    )


def test_observed_bars_require_whole_window_containment_and_finality() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")

    short_window = _resolved_window(
        end_exclusive="2026-01-01T00:50:00Z",
        cutoff_alignment_ns=300 * NS_PER_SECOND,
    )
    boundary_open = _ns("2026-01-01T00:45:00Z")
    with pytest.raises(
        module.ObservedBarOutsideWindowError,
        match="whole bar",
    ) as outside_error:
        _assess_exact_coverage(
            module,
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=short_window,
            duration_ns=str(duration),
            observations=(_observation(boundary_open, source="boundary"),),
        )
    outside_context = outside_error.value.context
    assert outside_context.stream_id == "asset_bars"
    assert outside_context.instrument_id == "ASSET.XEUR"
    assert outside_context.duration_ns == str(duration)
    assert outside_context.source_open_ns == str(boundary_open)
    assert outside_context.source_close_ns == str(boundary_open + duration)
    assert outside_context.source_artifact_ids == ("boundary",)
    assert outside_context.logical_payload_sha256 == (SHA_A,)
    assert outside_context.expected_window_start_ns == str(first)
    assert outside_context.expected_window_end_exclusive_ns == str(
        _ns("2026-01-01T00:50:00Z")
    )

    unsettled_window = _resolved_window(
        resolution_time="2026-01-01T00:50:00Z",
        settle_buffer_seconds=5,
    )
    forming_open = first + (3 * duration)
    with pytest.raises(
        module.FormingBarError,
        match="forming|settled",
    ) as forming_error:
        _assess_exact_coverage(
            module,
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=unsettled_window,
            duration_ns=str(duration),
            observations=(_observation(forming_open, source="forming"),),
        )
    forming_context = forming_error.value.context
    assert forming_context.source_open_ns == str(forming_open)
    assert forming_context.source_close_ns == str(forming_open + duration)
    assert forming_context.expected_settled_through_ns == str(
        _ns("2026-01-01T00:49:55Z")
    )
    assert forming_context.source_artifact_ids == ("forming",)
    assert forming_context.logical_payload_sha256 == (SHA_A,)


def test_unaligned_observation_error_retains_structured_audit_context() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    unaligned_open = first + 1

    with pytest.raises(module.CoverageError, match="aligned") as error:
        _assess_exact_coverage(
            module,
            stream_id="asset_bars",
            instrument_id="ASSET.XEUR",
            window=_resolved_window(),
            duration_ns=str(duration),
            observations=(_observation(unaligned_open, source="unaligned-source"),),
        )

    context = error.value.context
    assert context.stream_id == "asset_bars"
    assert context.instrument_id == "ASSET.XEUR"
    assert context.duration_ns == str(duration)
    assert context.source_open_ns == str(unaligned_open)
    assert context.source_close_ns == str(unaligned_open + duration)
    assert context.source_artifact_ids == ("unaligned-source",)
    assert context.logical_payload_sha256 == (SHA_A,)
    assert context.expected_open_alignment_ns == str(duration)
    assert context.expected_window_start_ns == str(first)


def test_complete_coverage_result_has_exact_fields_and_deterministic_order() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    observations = tuple(
        _observation(
            first + (index * duration),
            source=f"source-{index}",
            repaired=index == 2,
        )
        for index in reversed(range(4))
    )

    result = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=_resolved_window(),
        duration_ns=str(duration),
        observations=observations,
    )

    assert result.to_dict() == {
        "schema_version": "nt-v4-validation-coverage-result/v1",
        "stream_id": "asset_bars",
        "instrument_id": "ASSET.XEUR",
        "duration_ns": str(duration),
        "window_start_ns": str(first),
        "window_end_exclusive_ns": str(_ns("2026-01-01T01:00:00Z")),
        "expected_first_open_ns": str(first),
        "expected_last_open_ns": str(first + (3 * duration)),
        "observed_first_open_ns": str(first),
        "observed_last_open_ns": str(first + (3 * duration)),
        "expected_count": 4,
        "observed_count": 4,
        "identical_overlap_count": 0,
        "identical_overlap_evidence": [],
        "observation_evidence": [
            {
                "source_open_ns": str(first + (index * duration)),
                "logical_payload_sha256": SHA_A,
                "source_artifact_ids": [f"source-{index}"],
                "repaired_source_artifact_ids": (
                    [f"source-{index}"] if index == 2 else []
                ),
            }
            for index in range(4)
        ],
        "repaired_count": 1,
        "missing_count": 0,
        "pre_listing_count": 0,
        "first_public_open_ns": None,
        "pre_listing_first_open_ns": None,
        "pre_listing_last_open_ns": None,
        "pre_listing_evidence_id": None,
        "pre_listing_response_sha256": None,
        "repaired_open_ns": [str(first + (2 * duration))],
        "missing_open_ns": [],
        "status": "qualified",
    }


def test_coverage_result_rejects_internally_inconsistent_counts_and_order() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    result = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=_resolved_window(),
        duration_ns=str(duration),
        observations=tuple(
            _observation(first + (index * duration), source=f"source-{index}")
            for index in range(4)
        ),
    )

    with pytest.raises(ValueError, match="expected_count|counts"):
        replace(result, expected_count=5)
    with pytest.raises(ValueError, match="strictly increasing|order"):
        replace(
            result,
            repaired_count=2,
            repaired_open_ns=(str(first + duration), str(first)),
        )


def test_coverage_result_recomputes_observed_and_overlap_invariants() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    result = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=_resolved_window(),
        duration_ns=str(duration),
        observations=(
            _observation(first, source="archive-a"),
            _observation(first, source="archive-b"),
            _observation(first + (2 * duration), source="repair", repaired=True),
            _observation(first + (3 * duration), source="archive-c"),
        ),
    )

    assert result.missing_open_ns == (str(first + duration),)
    with pytest.raises(ValueError, match="observed.*first|canonical"):
        replace(result, observed_first_open_ns=str(first + (2 * duration)))
    with pytest.raises(ValueError, match="observed.*first|canonical"):
        replace(
            result,
            observed_count=2,
            missing_count=2,
            missing_open_ns=(str(first), str(first + duration)),
        )
    with pytest.raises(ValueError, match="repaired|observed|missing"):
        replace(
            result,
            repaired_open_ns=(str(first + duration),),
        )
    with pytest.raises(ValueError, match="overlap"):
        replace(result, identical_overlap_count=0)
    with pytest.raises(ValueError, match="overlap"):
        replace(result, identical_overlap_evidence=())


def test_coverage_result_recomputes_observed_last_from_trailing_missing_slots() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    result = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=_resolved_window(),
        duration_ns=str(duration),
        observations=tuple(
            _observation(first + (index * duration), source=f"source-{index}")
            for index in range(3)
        ),
    )

    assert result.observed_last_open_ns == str(first + (2 * duration))
    with pytest.raises(ValueError, match="observed.*last|canonical"):
        replace(result, observed_last_open_ns=str(first + (3 * duration)))


def test_coverage_result_rejects_string_subclasses_in_optional_derived_fields() -> None:
    module = _coverage_module()
    duration = 900 * NS_PER_SECOND
    first = _ns("2026-01-01T00:00:00Z")
    observations = tuple(
        _observation(first + (index * duration), source=f"source-{index}")
        for index in range(4)
    )
    result = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=_resolved_window(),
        duration_ns=str(duration),
        observations=observations,
    )
    for field_name in (
        "expected_first_open_ns",
        "expected_last_open_ns",
        "observed_first_open_ns",
        "observed_last_open_ns",
    ):
        value = getattr(result, field_name)
        if value is None:
            raise AssertionError(f"fixture unexpectedly omitted {field_name}")
        with pytest.raises((TypeError, ValueError), match=field_name):
            replace(result, **{field_name: TextSubclass(value)})

    public_first = first + (2 * duration)
    pre_listing = _assess_exact_coverage(
        module,
        stream_id="asset_bars",
        instrument_id="ASSET.XEUR",
        window=_resolved_window(),
        duration_ns=str(duration),
        observations=observations[2:],
        first_public_bar_evidence=module.FirstPublicBarEvidence(
            first_public_open_ns=str(public_first),
            evidence_id="first-public-response:asset-bars",
            response_sha256=SHA_B,
        ),
    )
    for field_name in (
        "first_public_open_ns",
        "pre_listing_first_open_ns",
        "pre_listing_last_open_ns",
        "pre_listing_evidence_id",
        "pre_listing_response_sha256",
    ):
        value = getattr(pre_listing, field_name)
        if value is None:
            raise AssertionError(f"fixture unexpectedly omitted {field_name}")
        with pytest.raises((TypeError, ValueError), match=field_name):
            replace(pre_listing, **{field_name: TextSubclass(value)})


def test_canonical_observation_evidence_rejects_string_subclasses() -> None:
    module = _coverage_module()
    first = _ns("2026-01-01T00:00:00Z")
    evidence = module.CanonicalObservationEvidence(
        source_open_ns=str(first),
        logical_payload_sha256=SHA_A,
        source_artifact_ids=("archive-a",),
        repaired_source_artifact_ids=(),
    )

    with pytest.raises((TypeError, ValueError), match="source_open_ns"):
        replace(evidence, source_open_ns=TextSubclass(evidence.source_open_ns))
    with pytest.raises((TypeError, ValueError), match="logical_payload_sha256"):
        replace(
            evidence,
            logical_payload_sha256=TextSubclass(evidence.logical_payload_sha256),
        )
    with pytest.raises((TypeError, ValueError), match="source_artifact_ids"):
        replace(
            evidence,
            source_artifact_ids=(TextSubclass("archive-a"),),
        )


def test_generic_window_and_coverage_modules_have_no_adapter_literals() -> None:
    root = Path(__file__).resolve().parents[3]
    forbidden = ("s11", "btc", "binance", "usdt", '"5m"', '"1h"')
    for relative in ("ntv4/validation/window.py", "ntv4/validation/coverage.py"):
        source = (root / relative).read_text(encoding="utf-8").lower()
        for token in forbidden:
            assert token not in source, f"{relative} contains adapter literal {token}"
