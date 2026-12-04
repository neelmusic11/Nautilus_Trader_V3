"""Stable CLI outcomes and required-child aggregation."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import IntEnum
from types import MappingProxyType
from typing import TypeAlias


class OutcomeCode(IntEnum):
    SUCCESS = 0
    INVALID_CONFIGURATION = 2
    SOURCE_BINDING_MISMATCH = 3
    ACQUISITION_UNAVAILABLE = 4
    SOURCE_ARTIFACT_MISMATCH = 5
    DATA_VALIDATION_FAILURE = 6
    CATALOG_INVENTORY_MISMATCH = 7
    SIMULATION_COMPARISON_MISMATCH = 8
    RESTART_READINESS_MISMATCH = 9
    AGGREGATE_FAILURE = 10
    INTERNAL_ERROR = 70


OUTCOME_DESCRIPTIONS: Mapping[OutcomeCode, str] = MappingProxyType(
    {
        OutcomeCode.SUCCESS: "success",
        OutcomeCode.INVALID_CONFIGURATION: "invalid configuration, window, or universe",
        OutcomeCode.SOURCE_BINDING_MISMATCH: "source identity or binding mismatch",
        OutcomeCode.ACQUISITION_UNAVAILABLE: (
            "acquisition or public-network unavailable"
        ),
        OutcomeCode.SOURCE_ARTIFACT_MISMATCH: ("checksum or source-artifact mismatch"),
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
)


@dataclass(frozen=True)
class ChildOutcome:
    name: str
    outcome: OutcomeCode
    required: bool = True
    succeeded: bool | None = None

    def __post_init__(self) -> None:
        if type(self.name) is not str:
            raise TypeError("child outcome name must be an exact string")
        if not self.name:
            raise ValueError("child outcome name must be a nonempty string")
        if type(self.outcome) is int:
            try:
                object.__setattr__(self, "outcome", OutcomeCode(self.outcome))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"unknown child outcome: {self.outcome!r}") from exc
        elif type(self.outcome) is not OutcomeCode:
            raise TypeError("outcome must be OutcomeCode or exact int")
        if not isinstance(self.required, bool):
            raise TypeError("required must be a boolean")
        if self.succeeded is None:
            object.__setattr__(self, "succeeded", self.outcome is OutcomeCode.SUCCESS)
        elif not isinstance(self.succeeded, bool):
            raise TypeError("succeeded must be a boolean or null")


OutcomeInput: TypeAlias = OutcomeCode | ChildOutcome | BaseException | int


def aggregate_outcomes(children: Iterable[OutcomeInput]) -> OutcomeCode:
    """Aggregate required children without permitting a false success."""

    expected_failures: set[OutcomeCode] = set()
    try:
        for child in children:
            if isinstance(child, BaseException):
                return OutcomeCode.INTERNAL_ERROR
            if type(child) is ChildOutcome:
                if not child.required:
                    continue
                should_succeed = child.outcome is OutcomeCode.SUCCESS
                if child.succeeded is not should_succeed:
                    return OutcomeCode.INTERNAL_ERROR
                outcome = child.outcome
            elif type(child) is OutcomeCode:
                outcome = child
            elif type(child) is int:
                try:
                    outcome = OutcomeCode(child)
                except (TypeError, ValueError):
                    return OutcomeCode.INTERNAL_ERROR
            else:
                return OutcomeCode.INTERNAL_ERROR
            if outcome is OutcomeCode.INTERNAL_ERROR:
                return OutcomeCode.INTERNAL_ERROR
            if outcome is not OutcomeCode.SUCCESS:
                expected_failures.add(outcome)
    except Exception:
        return OutcomeCode.INTERNAL_ERROR
    if not expected_failures:
        return OutcomeCode.SUCCESS
    if OutcomeCode.AGGREGATE_FAILURE in expected_failures:
        return OutcomeCode.AGGREGATE_FAILURE
    if len(expected_failures) == 1:
        return next(iter(expected_failures))
    return OutcomeCode.AGGREGATE_FAILURE
