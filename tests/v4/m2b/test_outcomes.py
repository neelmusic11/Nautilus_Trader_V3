from __future__ import annotations

from decimal import Decimal
from enum import IntEnum
from fractions import Fraction

import pytest

from ntv4.validation.outcomes import (
    OUTCOME_DESCRIPTIONS,
    ChildOutcome,
    OutcomeCode,
    aggregate_outcomes,
)


class ForeignOutcome(IntEnum):
    INVALID_CONFIGURATION = 2


class IntSubclass(int):
    pass


class TextSubclass(str):
    pass


class NumericDuck:
    def __int__(self) -> int:
        return 2

    def __index__(self) -> int:
        return 2


UNSUPPORTED_NUMERIC_OUTCOMES = (
    False,
    2.0,
    Decimal("2"),
    Fraction(2, 1),
    ForeignOutcome.INVALID_CONFIGURATION,
    IntSubclass(2),
    NumericDuck(),
)


@pytest.mark.parametrize(
    ("outcome", "numeric"),
    [
        (OutcomeCode.SUCCESS, 0),
        (OutcomeCode.INVALID_CONFIGURATION, 2),
        (OutcomeCode.SOURCE_BINDING_MISMATCH, 3),
        (OutcomeCode.ACQUISITION_UNAVAILABLE, 4),
        (OutcomeCode.SOURCE_ARTIFACT_MISMATCH, 5),
        (OutcomeCode.DATA_VALIDATION_FAILURE, 6),
        (OutcomeCode.CATALOG_INVENTORY_MISMATCH, 7),
        (OutcomeCode.SIMULATION_COMPARISON_MISMATCH, 8),
        (OutcomeCode.RESTART_READINESS_MISMATCH, 9),
        (OutcomeCode.AGGREGATE_FAILURE, 10),
        (OutcomeCode.INTERNAL_ERROR, 70),
    ],
)
def test_every_stable_outcome_code_is_mapped(
    outcome: OutcomeCode, numeric: int
) -> None:
    assert int(outcome) == numeric
    assert OUTCOME_DESCRIPTIONS[outcome]


def test_outcome_descriptions_match_the_approved_table_byte_for_byte() -> None:
    assert dict(OUTCOME_DESCRIPTIONS) == {
        OutcomeCode.SUCCESS: "success",
        OutcomeCode.INVALID_CONFIGURATION: (
            "invalid configuration, window, or universe"
        ),
        OutcomeCode.SOURCE_BINDING_MISMATCH: (
            "source identity or binding mismatch"
        ),
        OutcomeCode.ACQUISITION_UNAVAILABLE: (
            "acquisition or public-network unavailable"
        ),
        OutcomeCode.SOURCE_ARTIFACT_MISMATCH: (
            "checksum or source-artifact mismatch"
        ),
        OutcomeCode.DATA_VALIDATION_FAILURE: (
            "timestamp, OHLCV, duplicate, normalization, or coverage failure"
        ),
        OutcomeCode.CATALOG_INVENTORY_MISMATCH: (
            "catalog materialization or inventory mismatch"
        ),
        OutcomeCode.SIMULATION_COMPARISON_MISMATCH: (
            "simulation, golden, trace, or comparison-generation mismatch"
        ),
        OutcomeCode.RESTART_READINESS_MISMATCH: "restart or readiness mismatch",
        OutcomeCode.AGGREGATE_FAILURE: (
            "aggregate required-item failure spanning two or more nonzero classes"
        ),
        OutcomeCode.INTERNAL_ERROR: "internal or unexpected failure",
    }


def test_empty_and_successful_children_aggregate_to_success() -> None:
    assert aggregate_outcomes(()) is OutcomeCode.SUCCESS
    assert aggregate_outcomes((OutcomeCode.SUCCESS, OutcomeCode.SUCCESS)) is (
        OutcomeCode.SUCCESS
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (0, OutcomeCode.SUCCESS),
        (2, OutcomeCode.INVALID_CONFIGURATION),
        (6, OutcomeCode.DATA_VALIDATION_FAILURE),
    ],
)
def test_exact_builtin_int_outcomes_are_supported(
    raw: int, expected: OutcomeCode
) -> None:
    assert type(raw) is int
    assert aggregate_outcomes((raw,)) is expected

    child = ChildOutcome(name="raw-int", outcome=raw)
    assert child.outcome is expected
    assert child.succeeded is (expected is OutcomeCode.SUCCESS)


def test_child_outcome_name_requires_exact_builtin_string() -> None:
    child = ChildOutcome(name="exact", outcome=OutcomeCode.SUCCESS)

    assert child.name == "exact"
    with pytest.raises(TypeError, match="name.*exact string"):
        ChildOutcome(
            name=TextSubclass("subclass"),
            outcome=OutcomeCode.SUCCESS,
        )


@pytest.mark.parametrize("value", UNSUPPORTED_NUMERIC_OUTCOMES)
def test_aggregate_rejects_numeric_lookalikes(value: object) -> None:
    assert aggregate_outcomes((value,)) is OutcomeCode.INTERNAL_ERROR  # type: ignore[arg-type]


@pytest.mark.parametrize("value", UNSUPPORTED_NUMERIC_OUTCOMES)
def test_child_outcome_rejects_numeric_lookalikes(value: object) -> None:
    with pytest.raises(TypeError, match="OutcomeCode or exact int"):
        ChildOutcome(name="unsupported", outcome=value)  # type: ignore[arg-type]


def test_one_or_many_failures_of_one_expected_class_return_that_class() -> None:
    outcome = OutcomeCode.DATA_VALIDATION_FAILURE

    assert aggregate_outcomes((outcome,)) is outcome
    assert aggregate_outcomes((outcome, outcome, OutcomeCode.SUCCESS)) is outcome


def test_distinct_expected_classes_aggregate_to_ten() -> None:
    assert (
        aggregate_outcomes(
            (OutcomeCode.INVALID_CONFIGURATION, OutcomeCode.DATA_VALIDATION_FAILURE)
        )
        is OutcomeCode.AGGREGATE_FAILURE
    )


def test_unexpected_exception_or_unknown_code_maps_to_internal_error() -> None:
    assert aggregate_outcomes((RuntimeError("boom"),)) is OutcomeCode.INTERNAL_ERROR
    assert aggregate_outcomes((999,)) is OutcomeCode.INTERNAL_ERROR


def test_unexpected_exception_raised_during_iteration_maps_to_internal_error() -> None:
    def children():
        yield OutcomeCode.SUCCESS
        raise RuntimeError("iterator failed")

    assert aggregate_outcomes(children()) is OutcomeCode.INTERNAL_ERROR


def test_required_failed_child_cannot_be_reported_as_success() -> None:
    inconsistent = ChildOutcome(
        name="required-stream",
        outcome=OutcomeCode.SUCCESS,
        required=True,
        succeeded=False,
    )

    assert aggregate_outcomes((inconsistent,)) is OutcomeCode.INTERNAL_ERROR


def test_nonrequired_failure_does_not_override_required_success() -> None:
    optional = ChildOutcome(
        name="optional-diagnostic",
        outcome=OutcomeCode.ACQUISITION_UNAVAILABLE,
        required=False,
        succeeded=False,
    )

    assert aggregate_outcomes((OutcomeCode.SUCCESS, optional)) is OutcomeCode.SUCCESS
