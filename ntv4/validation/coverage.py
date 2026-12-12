"""Provider-neutral exact slot coverage and conservative disk preflight."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from enum import Enum

from .canonical import MAX_U64, require_sha256, require_u64_string, validate_json_count
from .storage import (
    ExactRatio,
    STORAGE_PROFILE_SCHEMA_VERSION,
    StorageObservationProfile,
    checked_add_u64,
    checked_ceil_ratio_u64,
    checked_mul_u64,
)
from .window import ResolvedWindow


COVERAGE_RESULT_SCHEMA_VERSION = "nt-v4-validation-coverage-result/v1"
DISK_PREFLIGHT_SCHEMA_VERSION = "nt-v4-validation-disk-preflight/v1"
EVIDENCE_DISK_PREFLIGHT_SCHEMA_VERSION = "nt-v4-validation-disk-preflight/v2"
EVIDENCE_DISK_PREFLIGHT_FORMULA_ID = "nt-v4-evidence-storage-formula/v1"
INHERITED_MINIMUM_FREE_AFTER_BYTES = 25_000_000_000


def _text(value: object, field_name: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field_name} must be a nonempty exact string")
    return value


def _u64(value: str, field_name: str) -> int:
    try:
        require_u64_string(value)
    except (TypeError, ValueError) as exc:
        raise type(exc)(f"{field_name}: {exc}") from exc
    return int(value)


def _optional_u64(value: str | None, field_name: str) -> int | None:
    if value is None:
        return None
    if type(value) is not str:
        raise TypeError(f"{field_name} must be an exact string or None")
    return _u64(value, field_name)


def _optional_text(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    if type(value) is not str:
        raise TypeError(f"{field_name} must be an exact string or None")
    return _text(value, field_name)


def _optional_sha256(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    if type(value) is not str:
        raise TypeError(f"{field_name} must be an exact string or None")
    return require_sha256(value, field_name=field_name)


def _nonnegative_decimal(value: str, field_name: str) -> int:
    if type(value) is not str:
        raise TypeError(f"{field_name} must be an exact decimal string")
    if not value or not value.isascii() or not value.isdecimal():
        raise ValueError(f"{field_name} must be a canonical decimal string")
    if len(value) > 1 and value.startswith("0"):
        raise ValueError(f"{field_name} must not contain leading zeroes")
    return int(value)


def _bounded_bytes(value: object, field_name: str, *, positive: bool) -> int:
    if type(value) is not int:
        raise TypeError(f"{field_name} must be an exact integer")
    minimum = 1 if positive else 0
    if not minimum <= value <= MAX_U64:
        qualifier = "positive " if positive else "nonnegative "
        raise ValueError(f"{field_name} must be a {qualifier}unsigned byte count")
    return value


def _canonical_slot_arithmetic(
    *,
    start: int,
    end: int,
    duration: int,
) -> tuple[int | None, int | None, int]:
    first = ((start + duration - 1) // duration) * duration
    if first + duration > end:
        return None, None, 0
    count = ((end - duration - first) // duration) + 1
    last = first + ((count - 1) * duration)
    return first, last, count


@dataclass(frozen=True)
class ExpectedSlotBounds:
    start_ns: str
    end_exclusive_ns: str
    duration_ns: str
    first_open_ns: str | None
    last_open_ns: str | None
    count: int

    def __post_init__(self) -> None:
        start = _u64(self.start_ns, "start_ns")
        end = _u64(self.end_exclusive_ns, "end_exclusive_ns")
        duration = _u64(self.duration_ns, "duration_ns")
        if start >= end:
            raise ValueError("start_ns must be before end_exclusive_ns")
        if duration <= 0:
            raise ValueError("duration_ns must be positive")
        validate_json_count(self.count)
        _optional_u64(self.first_open_ns, "first_open_ns")
        _optional_u64(self.last_open_ns, "last_open_ns")
        canonical_first, canonical_last, canonical_count = _canonical_slot_arithmetic(
            start=start,
            end=end,
            duration=duration,
        )
        validate_json_count(canonical_count)
        canonical_first_text = (
            str(canonical_first) if canonical_first is not None else None
        )
        canonical_last_text = (
            str(canonical_last) if canonical_last is not None else None
        )
        if (
            self.count != canonical_count
            or self.first_open_ns != canonical_first_text
            or self.last_open_ns != canonical_last_text
        ):
            raise ValueError(
                "expected slot bounds must equal the complete canonical range"
            )

    def iter_open_times_ns(self) -> Iterator[str]:
        """Yield canonical opens without allocating the complete slot range."""

        if self.first_open_ns is None:
            return
        first = int(self.first_open_ns)
        duration = int(self.duration_ns)
        for index in range(self.count):
            yield str(first + (index * duration))


def expected_slot_bounds(
    *, start_ns: str, end_exclusive_ns: str, duration_ns: str
) -> ExpectedSlotBounds:
    """Return exact fixed-duration slots wholly contained in a half-open window."""

    start = _u64(start_ns, "start_ns")
    end = _u64(end_exclusive_ns, "end_exclusive_ns")
    duration = _u64(duration_ns, "duration_ns")
    if start >= end:
        raise ValueError("start_ns must be before end_exclusive_ns")
    if duration <= 0:
        raise ValueError("duration_ns must be positive")
    first, last, count = _canonical_slot_arithmetic(
        start=start,
        end=end,
        duration=duration,
    )
    validate_json_count(count)
    if first is None or last is None:
        return ExpectedSlotBounds(
            start_ns=start_ns,
            end_exclusive_ns=end_exclusive_ns,
            duration_ns=duration_ns,
            first_open_ns=None,
            last_open_ns=None,
            count=0,
        )
    return ExpectedSlotBounds(
        start_ns=start_ns,
        end_exclusive_ns=end_exclusive_ns,
        duration_ns=duration_ns,
        first_open_ns=str(first),
        last_open_ns=str(last),
        count=count,
    )


@dataclass(frozen=True)
class BarObservation:
    source_open_ns: str
    logical_payload_sha256: str
    source_artifact_id: str
    repaired: bool

    def __post_init__(self) -> None:
        _u64(self.source_open_ns, "source_open_ns")
        require_sha256(
            self.logical_payload_sha256,
            field_name="logical_payload_sha256",
        )
        _text(self.source_artifact_id, "source_artifact_id")
        if type(self.repaired) is not bool:
            raise TypeError("repaired must be an exact boolean")


@dataclass(frozen=True)
class FirstPublicBarEvidence:
    first_public_open_ns: str
    evidence_id: str
    response_sha256: str

    def __post_init__(self) -> None:
        _u64(self.first_public_open_ns, "first_public_open_ns")
        _text(self.evidence_id, "evidence_id")
        require_sha256(self.response_sha256, field_name="response_sha256")


@dataclass(frozen=True)
class IdenticalOverlapEvidence:
    source_open_ns: str
    logical_payload_sha256: str
    source_artifact_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        _u64(self.source_open_ns, "source_open_ns")
        require_sha256(
            self.logical_payload_sha256,
            field_name="logical_payload_sha256",
        )
        if type(self.source_artifact_ids) is not tuple:
            raise TypeError("source_artifact_ids must be an exact tuple")
        if len(self.source_artifact_ids) < 2:
            raise ValueError("identical overlap evidence requires two source rows")
        for artifact_id in self.source_artifact_ids:
            _text(artifact_id, "source_artifact_ids")
        if self.source_artifact_ids != tuple(sorted(self.source_artifact_ids)):
            raise ValueError("source_artifact_ids must be canonically ordered")
        if len(set(self.source_artifact_ids)) != len(self.source_artifact_ids):
            raise ValueError("source_artifact_ids must be unique")

    @property
    def overlap_count(self) -> int:
        return len(self.source_artifact_ids) - 1

    def to_dict(self) -> dict[str, object]:
        return {
            "source_open_ns": self.source_open_ns,
            "logical_payload_sha256": self.logical_payload_sha256,
            "source_artifact_ids": list(self.source_artifact_ids),
        }


@dataclass(frozen=True)
class CanonicalObservationEvidence:
    source_open_ns: str
    logical_payload_sha256: str
    source_artifact_ids: tuple[str, ...]
    repaired_source_artifact_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        _u64(self.source_open_ns, "source_open_ns")
        require_sha256(
            self.logical_payload_sha256,
            field_name="logical_payload_sha256",
        )
        if type(self.source_artifact_ids) is not tuple:
            raise TypeError("source_artifact_ids must be an exact tuple")
        if not self.source_artifact_ids:
            raise ValueError("source_artifact_ids cannot be empty")
        if type(self.repaired_source_artifact_ids) is not tuple:
            raise TypeError("repaired_source_artifact_ids must be an exact tuple")
        for artifact_id in self.source_artifact_ids:
            _text(artifact_id, "source_artifact_ids")
        for artifact_id in self.repaired_source_artifact_ids:
            _text(artifact_id, "repaired_source_artifact_ids")
        if self.source_artifact_ids != tuple(sorted(set(self.source_artifact_ids))):
            raise ValueError(
                "source_artifact_ids must be unique and canonically ordered"
            )
        if self.repaired_source_artifact_ids != tuple(
            sorted(set(self.repaired_source_artifact_ids))
        ):
            raise ValueError(
                "repaired_source_artifact_ids must be unique and canonically ordered"
            )
        if not set(self.repaired_source_artifact_ids).issubset(
            self.source_artifact_ids
        ):
            raise ValueError(
                "repaired_source_artifact_ids must be a subset of source_artifact_ids"
            )

    def to_dict(self) -> dict[str, object]:
        return {
            "source_open_ns": self.source_open_ns,
            "logical_payload_sha256": self.logical_payload_sha256,
            "source_artifact_ids": list(self.source_artifact_ids),
            "repaired_source_artifact_ids": list(self.repaired_source_artifact_ids),
        }


@dataclass(frozen=True)
class CoverageAuditContext:
    stream_id: str
    instrument_id: str
    duration_ns: str
    source_open_ns: str
    source_close_ns: str
    source_artifact_ids: tuple[str, ...]
    logical_payload_sha256: tuple[str, ...]
    expected_open_alignment_ns: str
    expected_window_start_ns: str
    expected_window_end_exclusive_ns: str
    expected_settled_through_ns: str

    def __post_init__(self) -> None:
        _text(self.stream_id, "stream_id")
        _text(self.instrument_id, "instrument_id")
        duration = _u64(self.duration_ns, "duration_ns")
        if duration <= 0:
            raise ValueError("duration_ns must be positive")
        source_open = _u64(self.source_open_ns, "source_open_ns")
        source_close = _nonnegative_decimal(
            self.source_close_ns,
            "source_close_ns",
        )
        if source_close != source_open + duration:
            raise ValueError("source_close_ns must equal source_open_ns plus duration")
        if type(self.source_artifact_ids) is not tuple:
            raise TypeError("source_artifact_ids must be an exact tuple")
        if type(self.logical_payload_sha256) is not tuple:
            raise TypeError("logical_payload_sha256 must be an exact tuple")
        if not self.source_artifact_ids:
            raise ValueError("source_artifact_ids cannot be empty")
        if len(self.source_artifact_ids) != len(self.logical_payload_sha256):
            raise ValueError("source artifact and payload evidence counts disagree")
        for artifact_id in self.source_artifact_ids:
            _text(artifact_id, "source_artifact_ids")
        for digest in self.logical_payload_sha256:
            require_sha256(digest, field_name="logical_payload_sha256")
        alignment = _u64(
            self.expected_open_alignment_ns,
            "expected_open_alignment_ns",
        )
        if alignment != duration:
            raise ValueError("expected open alignment must equal duration_ns")
        window_start = _u64(
            self.expected_window_start_ns,
            "expected_window_start_ns",
        )
        window_end = _u64(
            self.expected_window_end_exclusive_ns,
            "expected_window_end_exclusive_ns",
        )
        if window_start >= window_end:
            raise ValueError("expected coverage window must be nonempty")
        _u64(self.expected_settled_through_ns, "expected_settled_through_ns")

    def to_dict(self) -> dict[str, object]:
        return {
            "stream_id": self.stream_id,
            "instrument_id": self.instrument_id,
            "duration_ns": self.duration_ns,
            "source_open_ns": self.source_open_ns,
            "source_close_ns": self.source_close_ns,
            "source_artifact_ids": list(self.source_artifact_ids),
            "logical_payload_sha256": list(self.logical_payload_sha256),
            "expected_open_alignment_ns": self.expected_open_alignment_ns,
            "expected_window_start_ns": self.expected_window_start_ns,
            "expected_window_end_exclusive_ns": (self.expected_window_end_exclusive_ns),
            "expected_settled_through_ns": self.expected_settled_through_ns,
        }


@dataclass(frozen=True)
class FirstPublicEvidenceAuditContext:
    stream_id: str
    instrument_id: str
    duration_ns: str
    first_public_open_ns: str
    evidence_id: str
    response_sha256: str
    window_start_ns: str
    window_end_exclusive_ns: str
    expected_first_open_ns: str | None
    expected_last_open_ns: str | None
    expected_count: int
    conflicting_source_open_ns: str | None = None
    conflicting_source_artifact_id: str | None = None
    conflicting_logical_payload_sha256: str | None = None

    def __post_init__(self) -> None:
        _text(self.stream_id, "stream_id")
        _text(self.instrument_id, "instrument_id")
        duration = _u64(self.duration_ns, "duration_ns")
        if duration <= 0:
            raise ValueError("duration_ns must be positive")
        _u64(self.first_public_open_ns, "first_public_open_ns")
        _text(self.evidence_id, "evidence_id")
        require_sha256(self.response_sha256, field_name="response_sha256")
        _u64(self.window_start_ns, "window_start_ns")
        _u64(self.window_end_exclusive_ns, "window_end_exclusive_ns")
        expected_first = _optional_u64(
            self.expected_first_open_ns,
            "expected_first_open_ns",
        )
        expected_last = _optional_u64(
            self.expected_last_open_ns,
            "expected_last_open_ns",
        )
        validate_json_count(self.expected_count)
        canonical = expected_slot_bounds(
            start_ns=self.window_start_ns,
            end_exclusive_ns=self.window_end_exclusive_ns,
            duration_ns=self.duration_ns,
        )
        if (
            expected_first
            != (
                int(canonical.first_open_ns)
                if canonical.first_open_ns is not None
                else None
            )
            or expected_last
            != (
                int(canonical.last_open_ns)
                if canonical.last_open_ns is not None
                else None
            )
            or self.expected_count != canonical.count
        ):
            raise ValueError("first-public context expected bounds are not canonical")
        conflict_values = (
            self.conflicting_source_open_ns,
            self.conflicting_source_artifact_id,
            self.conflicting_logical_payload_sha256,
        )
        if any(value is None for value in conflict_values):
            if not all(value is None for value in conflict_values):
                raise ValueError(
                    "conflicting source evidence must be wholly present or absent"
                )
        else:
            _optional_u64(
                self.conflicting_source_open_ns,
                "conflicting_source_open_ns",
            )
            _optional_text(
                self.conflicting_source_artifact_id,
                "conflicting_source_artifact_id",
            )
            _optional_sha256(
                self.conflicting_logical_payload_sha256,
                "conflicting_logical_payload_sha256",
            )

    def to_dict(self) -> dict[str, object]:
        return {
            "stream_id": self.stream_id,
            "instrument_id": self.instrument_id,
            "duration_ns": self.duration_ns,
            "first_public_open_ns": self.first_public_open_ns,
            "evidence_id": self.evidence_id,
            "response_sha256": self.response_sha256,
            "window_start_ns": self.window_start_ns,
            "window_end_exclusive_ns": self.window_end_exclusive_ns,
            "expected_first_open_ns": self.expected_first_open_ns,
            "expected_last_open_ns": self.expected_last_open_ns,
            "expected_count": self.expected_count,
            "conflicting_source_open_ns": self.conflicting_source_open_ns,
            "conflicting_source_artifact_id": (self.conflicting_source_artifact_id),
            "conflicting_logical_payload_sha256": (
                self.conflicting_logical_payload_sha256
            ),
        }


@dataclass(frozen=True)
class CoverageResourceAuditContext:
    stream_id: str
    instrument_id: str
    duration_ns: str
    window_start_ns: str
    window_end_exclusive_ns: str
    resource: str
    required: str
    limit: int

    def __post_init__(self) -> None:
        _text(self.stream_id, "stream_id")
        _text(self.instrument_id, "instrument_id")
        duration = _u64(self.duration_ns, "duration_ns")
        if duration <= 0:
            raise ValueError("duration_ns must be positive")
        window_start = _u64(self.window_start_ns, "window_start_ns")
        window_end = _u64(
            self.window_end_exclusive_ns,
            "window_end_exclusive_ns",
        )
        if window_start >= window_end:
            raise ValueError("coverage resource window must be nonempty")
        _text(self.resource, "resource")
        if self.resource not in (
            "expected_slots",
            "source_observations",
            "materialized_slots",
        ):
            raise ValueError("unknown coverage resource")
        _nonnegative_decimal(self.required, "required")
        validate_json_count(self.limit)

    def to_dict(self) -> dict[str, object]:
        return {
            "stream_id": self.stream_id,
            "instrument_id": self.instrument_id,
            "duration_ns": self.duration_ns,
            "window_start_ns": self.window_start_ns,
            "window_end_exclusive_ns": self.window_end_exclusive_ns,
            "resource": self.resource,
            "required": self.required,
            "limit": self.limit,
        }


@dataclass(frozen=True)
class CoverageResourceBudget:
    maximum_expected_slots: int
    maximum_source_observations: int
    maximum_materialized_slots: int

    def __post_init__(self) -> None:
        validate_json_count(self.maximum_expected_slots)
        validate_json_count(self.maximum_source_observations)
        validate_json_count(self.maximum_materialized_slots)


class CoverageStatus(str, Enum):
    QUALIFIED = "qualified"
    INCOMPLETE = "incomplete"


class CoverageError(ValueError):
    """Base error for invalid or incomplete exact coverage."""

    def __init__(
        self,
        message: str,
        *,
        context: (
            CoverageAuditContext
            | FirstPublicEvidenceAuditContext
            | CoverageResourceAuditContext
            | None
        ) = None,
    ) -> None:
        if context is not None and type(context) not in (
            CoverageAuditContext,
            FirstPublicEvidenceAuditContext,
            CoverageResourceAuditContext,
        ):
            raise TypeError("context must be an exact coverage audit context")
        self.context = context
        super().__init__(message)


class ConflictingDuplicateError(CoverageError):
    pass


class ObservedBarOutsideWindowError(CoverageError):
    pass


class FormingBarError(CoverageError):
    pass


class FirstPublicEvidenceError(CoverageError):
    pass


class CoverageResourceLimitError(CoverageError):
    def __init__(self, *, context: CoverageResourceAuditContext) -> None:
        if type(context) is not CoverageResourceAuditContext:
            raise TypeError("context must be an exact CoverageResourceAuditContext")
        self.resource = context.resource
        self.required = int(context.required)
        self.limit = context.limit
        super().__init__(
            f"coverage resource budget exceeded for {self.resource}: "
            f"required={self.required}, limit={self.limit}",
            context=context,
        )


class IncompleteCoverageError(CoverageError):
    def __init__(self, result: CoverageResult) -> None:
        self.result = result
        super().__init__(f"coverage has {result.missing_count} missing expected slots")


@dataclass(frozen=True)
class CoverageResult:
    schema_version: str
    stream_id: str
    instrument_id: str
    duration_ns: str
    window_start_ns: str
    window_end_exclusive_ns: str
    expected_first_open_ns: str | None
    expected_last_open_ns: str | None
    observed_first_open_ns: str | None
    observed_last_open_ns: str | None
    expected_count: int
    observed_count: int
    identical_overlap_count: int
    identical_overlap_evidence: tuple[IdenticalOverlapEvidence, ...]
    observation_evidence: tuple[CanonicalObservationEvidence, ...]
    repaired_count: int
    missing_count: int
    pre_listing_count: int
    first_public_open_ns: str | None
    pre_listing_first_open_ns: str | None
    pre_listing_last_open_ns: str | None
    pre_listing_evidence_id: str | None
    pre_listing_response_sha256: str | None
    repaired_open_ns: tuple[str, ...]
    missing_open_ns: tuple[str, ...]
    status: CoverageStatus

    def __post_init__(self) -> None:
        if (
            type(self.schema_version) is not str
            or self.schema_version != COVERAGE_RESULT_SCHEMA_VERSION
        ):
            raise ValueError("invalid coverage-result schema_version")
        _text(self.stream_id, "stream_id")
        _text(self.instrument_id, "instrument_id")
        duration = _u64(self.duration_ns, "duration_ns")
        if duration <= 0:
            raise ValueError("duration_ns must be positive")
        window_start = _u64(self.window_start_ns, "window_start_ns")
        window_end = _u64(self.window_end_exclusive_ns, "window_end_exclusive_ns")
        if window_start >= window_end:
            raise ValueError("coverage window start must be before end")
        for value in (
            self.expected_count,
            self.observed_count,
            self.identical_overlap_count,
            self.repaired_count,
            self.missing_count,
            self.pre_listing_count,
        ):
            validate_json_count(value)

        _optional_u64(self.expected_first_open_ns, "expected_first_open_ns")
        _optional_u64(self.expected_last_open_ns, "expected_last_open_ns")
        _optional_u64(self.observed_first_open_ns, "observed_first_open_ns")
        _optional_u64(self.observed_last_open_ns, "observed_last_open_ns")
        _optional_u64(self.first_public_open_ns, "first_public_open_ns")
        _optional_u64(
            self.pre_listing_first_open_ns,
            "pre_listing_first_open_ns",
        )
        _optional_u64(
            self.pre_listing_last_open_ns,
            "pre_listing_last_open_ns",
        )
        _optional_text(self.pre_listing_evidence_id, "pre_listing_evidence_id")
        _optional_sha256(
            self.pre_listing_response_sha256,
            "pre_listing_response_sha256",
        )

        original = expected_slot_bounds(
            start_ns=self.window_start_ns,
            end_exclusive_ns=self.window_end_exclusive_ns,
            duration_ns=self.duration_ns,
        )
        pre_listing_fields = (
            self.first_public_open_ns,
            self.pre_listing_first_open_ns,
            self.pre_listing_last_open_ns,
            self.pre_listing_evidence_id,
            self.pre_listing_response_sha256,
        )
        if self.pre_listing_count:
            if self.pre_listing_count > original.count:
                raise ValueError("pre_listing_count exceeds canonical expected slots")
            if any(value is None for value in pre_listing_fields):
                raise ValueError("pre-listing classification requires evidence")
            if original.first_open_ns is None:
                raise ValueError("empty canonical slots cannot be pre-listing")
            if self.pre_listing_first_open_ns != original.first_open_ns:
                raise ValueError("pre-listing first bound does not match the window")
            pre_listing_last = str(
                int(original.first_open_ns) + ((self.pre_listing_count - 1) * duration)
            )
            if self.pre_listing_last_open_ns != pre_listing_last:
                raise ValueError("pre-listing count and last bound disagree")
            public_first = int(pre_listing_last) + duration
            if self.first_public_open_ns != str(public_first):
                raise ValueError("first public open does not follow pre-listing range")
            if public_first >= window_end:
                raise ValueError("first public open is outside the coverage window")
            canonical_expected = expected_slot_bounds(
                start_ns=str(public_first),
                end_exclusive_ns=self.window_end_exclusive_ns,
                duration_ns=self.duration_ns,
            )
        elif any(value is not None for value in pre_listing_fields):
            raise ValueError("zero pre_listing_count cannot retain evidence fields")
        else:
            canonical_expected = original
        if self.pre_listing_count + canonical_expected.count != original.count:
            raise ValueError("pre-listing partition does not cover canonical slots")
        if (
            self.expected_count != canonical_expected.count
            or self.expected_first_open_ns != canonical_expected.first_open_ns
            or self.expected_last_open_ns != canonical_expected.last_open_ns
        ):
            raise ValueError(
                "expected_count and bounds must match the canonical expected slots"
            )

        if type(self.missing_open_ns) is not tuple:
            raise TypeError("missing_open_ns must be an exact tuple")
        missing_values = self._validate_slot_subset(
            self.missing_open_ns,
            field_name="missing_open_ns",
            expected=canonical_expected,
        )
        if self.missing_count != len(missing_values):
            raise ValueError("missing_count does not match missing_open_ns")
        missing_set = set(missing_values)

        if type(self.observation_evidence) is not tuple:
            raise TypeError("observation_evidence must be an exact tuple")
        observation_opens: list[int] = []
        prior_observation_open = -1
        for evidence in self.observation_evidence:
            if type(evidence) is not CanonicalObservationEvidence:
                raise TypeError(
                    "observation_evidence must contain exact evidence values"
                )
            open_ns = int(evidence.source_open_ns)
            if open_ns <= prior_observation_open:
                raise ValueError("observation_evidence must be strictly ordered")
            if not self._is_expected_slot(open_ns, canonical_expected):
                raise ValueError(
                    "observation_evidence must identify exact expected slots"
                )
            prior_observation_open = open_ns
            observation_opens.append(open_ns)
        observation_set = set(observation_opens)
        if observation_set & missing_set:
            raise ValueError(
                "canonical observed and missing slot evidence must be disjoint"
            )
        if len(observation_opens) + len(missing_values) != canonical_expected.count:
            raise ValueError(
                "observation and missing evidence must partition expected slots"
            )
        if self.observed_count != len(observation_opens):
            raise ValueError("observed_count does not match observation_evidence")
        canonical_observed_first = (
            str(observation_opens[0]) if observation_opens else None
        )
        canonical_observed_last = (
            str(observation_opens[-1]) if observation_opens else None
        )
        if self.observed_first_open_ns != canonical_observed_first:
            raise ValueError("observed first bound is not canonical")
        if self.observed_last_open_ns != canonical_observed_last:
            raise ValueError("observed last bound is not canonical")

        if type(self.repaired_open_ns) is not tuple:
            raise TypeError("repaired_open_ns must be an exact tuple")
        repaired_values = self._validate_slot_subset(
            self.repaired_open_ns,
            field_name="repaired_open_ns",
            expected=canonical_expected,
        )
        if self.repaired_count != len(repaired_values):
            raise ValueError("repaired_count does not match repaired_open_ns")
        canonical_repaired = tuple(
            int(evidence.source_open_ns)
            for evidence in self.observation_evidence
            if evidence.repaired_source_artifact_ids
        )
        if repaired_values != canonical_repaired:
            raise ValueError("repaired slots must be derived from observation evidence")

        if type(self.identical_overlap_evidence) is not tuple:
            raise TypeError("identical_overlap_evidence must be an exact tuple")
        for evidence in self.identical_overlap_evidence:
            if type(evidence) is not IdenticalOverlapEvidence:
                raise TypeError(
                    "identical_overlap_evidence must contain exact evidence values"
                )
        canonical_overlap_evidence = tuple(
            IdenticalOverlapEvidence(
                source_open_ns=evidence.source_open_ns,
                logical_payload_sha256=evidence.logical_payload_sha256,
                source_artifact_ids=evidence.source_artifact_ids,
            )
            for evidence in self.observation_evidence
            if len(evidence.source_artifact_ids) > 1
        )
        if self.identical_overlap_evidence != canonical_overlap_evidence:
            raise ValueError(
                "identical overlap evidence does not match observation evidence"
            )
        overlap_count = sum(
            evidence.overlap_count for evidence in canonical_overlap_evidence
        )
        validate_json_count(overlap_count)
        if self.identical_overlap_count != overlap_count:
            raise ValueError(
                "identical_overlap_count does not match identical overlap evidence"
            )

        if type(self.status) is not CoverageStatus:
            raise TypeError("status must be an exact CoverageStatus")
        canonical_status = (
            CoverageStatus.QUALIFIED
            if not missing_values
            else CoverageStatus.INCOMPLETE
        )
        if self.status is not canonical_status:
            raise ValueError("coverage status does not match missing slots")

    @staticmethod
    def _is_expected_slot(value: int, expected: ExpectedSlotBounds) -> bool:
        if expected.first_open_ns is None or expected.last_open_ns is None:
            return False
        first = int(expected.first_open_ns)
        last = int(expected.last_open_ns)
        duration = int(expected.duration_ns)
        return first <= value <= last and (value - first) % duration == 0

    @classmethod
    def _validate_slot_subset(
        cls,
        values: tuple[str, ...],
        *,
        field_name: str,
        expected: ExpectedSlotBounds,
    ) -> tuple[int, ...]:
        numeric = tuple(_u64(value, field_name) for value in values)
        if any(left >= right for left, right in zip(numeric, numeric[1:])):
            raise ValueError(f"{field_name} must be strictly increasing in order")
        if any(not cls._is_expected_slot(value, expected) for value in numeric):
            raise ValueError(f"{field_name} must be exact valid expected slots")
        return numeric

    def require_qualified(self) -> CoverageResult:
        if self.status is not CoverageStatus.QUALIFIED:
            raise IncompleteCoverageError(self)
        return self

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "stream_id": self.stream_id,
            "instrument_id": self.instrument_id,
            "duration_ns": self.duration_ns,
            "window_start_ns": self.window_start_ns,
            "window_end_exclusive_ns": self.window_end_exclusive_ns,
            "expected_first_open_ns": self.expected_first_open_ns,
            "expected_last_open_ns": self.expected_last_open_ns,
            "observed_first_open_ns": self.observed_first_open_ns,
            "observed_last_open_ns": self.observed_last_open_ns,
            "expected_count": self.expected_count,
            "observed_count": self.observed_count,
            "identical_overlap_count": self.identical_overlap_count,
            "identical_overlap_evidence": [
                evidence.to_dict() for evidence in self.identical_overlap_evidence
            ],
            "observation_evidence": [
                evidence.to_dict() for evidence in self.observation_evidence
            ],
            "repaired_count": self.repaired_count,
            "missing_count": self.missing_count,
            "pre_listing_count": self.pre_listing_count,
            "first_public_open_ns": self.first_public_open_ns,
            "pre_listing_first_open_ns": self.pre_listing_first_open_ns,
            "pre_listing_last_open_ns": self.pre_listing_last_open_ns,
            "pre_listing_evidence_id": self.pre_listing_evidence_id,
            "pre_listing_response_sha256": self.pre_listing_response_sha256,
            "repaired_open_ns": list(self.repaired_open_ns),
            "missing_open_ns": list(self.missing_open_ns),
            "status": self.status.value,
        }


def _coverage_audit_context(
    *,
    stream_id: str,
    instrument_id: str,
    duration_ns: str,
    duration: int,
    window: ResolvedWindow,
    observations: tuple[BarObservation, ...],
) -> CoverageAuditContext:
    if not observations:
        raise ValueError("coverage audit context requires source observations")
    source_open_ns = observations[-1].source_open_ns
    source_open = int(source_open_ns)
    return CoverageAuditContext(
        stream_id=stream_id,
        instrument_id=instrument_id,
        duration_ns=duration_ns,
        source_open_ns=source_open_ns,
        source_close_ns=str(source_open + duration),
        source_artifact_ids=tuple(
            observation.source_artifact_id for observation in observations
        ),
        logical_payload_sha256=tuple(
            observation.logical_payload_sha256 for observation in observations
        ),
        expected_open_alignment_ns=duration_ns,
        expected_window_start_ns=window.start_ns,
        expected_window_end_exclusive_ns=window.end_exclusive_ns,
        expected_settled_through_ns=window.settled_through_ns,
    )


def _first_public_evidence_context(
    *,
    stream_id: str,
    instrument_id: str,
    duration_ns: str,
    window: ResolvedWindow,
    initial: ExpectedSlotBounds,
    evidence: FirstPublicBarEvidence,
    conflicting_observation: BarObservation | None = None,
) -> FirstPublicEvidenceAuditContext:
    return FirstPublicEvidenceAuditContext(
        stream_id=stream_id,
        instrument_id=instrument_id,
        duration_ns=duration_ns,
        first_public_open_ns=evidence.first_public_open_ns,
        evidence_id=evidence.evidence_id,
        response_sha256=evidence.response_sha256,
        window_start_ns=window.start_ns,
        window_end_exclusive_ns=window.end_exclusive_ns,
        expected_first_open_ns=initial.first_open_ns,
        expected_last_open_ns=initial.last_open_ns,
        expected_count=initial.count,
        conflicting_source_open_ns=(
            conflicting_observation.source_open_ns
            if conflicting_observation is not None
            else None
        ),
        conflicting_source_artifact_id=(
            conflicting_observation.source_artifact_id
            if conflicting_observation is not None
            else None
        ),
        conflicting_logical_payload_sha256=(
            conflicting_observation.logical_payload_sha256
            if conflicting_observation is not None
            else None
        ),
    )


def _enforce_resource_limit(
    *,
    stream_id: str,
    instrument_id: str,
    duration_ns: str,
    window: ResolvedWindow,
    resource: str,
    required: int,
    limit: int,
) -> None:
    if required > limit:
        raise CoverageResourceLimitError(
            context=CoverageResourceAuditContext(
                stream_id=stream_id,
                instrument_id=instrument_id,
                duration_ns=duration_ns,
                window_start_ns=window.start_ns,
                window_end_exclusive_ns=window.end_exclusive_ns,
                resource=resource,
                required=str(required),
                limit=limit,
            )
        )


def assess_exact_coverage(
    *,
    stream_id: str,
    instrument_id: str,
    window: ResolvedWindow,
    duration_ns: str,
    observations: Sequence[BarObservation],
    resource_budget: CoverageResourceBudget,
    first_public_bar_evidence: FirstPublicBarEvidence | None = None,
) -> CoverageResult:
    """Assess one fixed-duration series against every exact expected slot."""

    _text(stream_id, "stream_id")
    _text(instrument_id, "instrument_id")
    if type(window) is not ResolvedWindow:
        raise TypeError("window must be an exact ResolvedWindow")
    window = ResolvedWindow(
        schema_version=window.schema_version,
        mode=window.mode,
        start_utc=window.start_utc,
        end_exclusive_utc=window.end_exclusive_utc,
        start_ns=window.start_ns,
        end_exclusive_ns=window.end_exclusive_ns,
        resolution_time_utc=window.resolution_time_utc,
        resolution_time_ns=window.resolution_time_ns,
        settle_buffer_seconds=window.settle_buffer_seconds,
        settled_through_ns=window.settled_through_ns,
        cutoff_alignment_ns=window.cutoff_alignment_ns,
        lookback=window.lookback,
    )
    duration = _u64(duration_ns, "duration_ns")
    if duration <= 0:
        raise ValueError("duration_ns must be positive")
    if type(observations) not in (tuple, list):
        raise TypeError("observations must be an exact tuple or list")
    if type(resource_budget) is not CoverageResourceBudget:
        raise TypeError("resource_budget must be an exact CoverageResourceBudget")
    resource_budget = CoverageResourceBudget(
        maximum_expected_slots=resource_budget.maximum_expected_slots,
        maximum_source_observations=(resource_budget.maximum_source_observations),
        maximum_materialized_slots=resource_budget.maximum_materialized_slots,
    )
    if (
        first_public_bar_evidence is not None
        and type(first_public_bar_evidence) is not FirstPublicBarEvidence
    ):
        raise TypeError(
            "first_public_bar_evidence must be an exact FirstPublicBarEvidence"
        )
    if first_public_bar_evidence is not None:
        first_public_bar_evidence = FirstPublicBarEvidence(
            first_public_open_ns=first_public_bar_evidence.first_public_open_ns,
            evidence_id=first_public_bar_evidence.evidence_id,
            response_sha256=first_public_bar_evidence.response_sha256,
        )

    _, _, required_expected_count = _canonical_slot_arithmetic(
        start=int(window.start_ns),
        end=int(window.end_exclusive_ns),
        duration=duration,
    )
    _enforce_resource_limit(
        stream_id=stream_id,
        instrument_id=instrument_id,
        duration_ns=duration_ns,
        window=window,
        resource="expected_slots",
        required=required_expected_count,
        limit=resource_budget.maximum_expected_slots,
    )
    initial = expected_slot_bounds(
        start_ns=window.start_ns,
        end_exclusive_ns=window.end_exclusive_ns,
        duration_ns=duration_ns,
    )
    source_observation_count = len(observations)
    _enforce_resource_limit(
        stream_id=stream_id,
        instrument_id=instrument_id,
        duration_ns=duration_ns,
        window=window,
        resource="source_observations",
        required=source_observation_count,
        limit=resource_budget.maximum_source_observations,
    )
    materialized_required = initial.count + source_observation_count
    _enforce_resource_limit(
        stream_id=stream_id,
        instrument_id=instrument_id,
        duration_ns=duration_ns,
        window=window,
        resource="materialized_slots",
        required=materialized_required,
        limit=resource_budget.maximum_materialized_slots,
    )
    validate_json_count(materialized_required)
    observation_objects = tuple(observations)
    if len(observation_objects) != source_observation_count:
        source_observation_count = len(observation_objects)
        _enforce_resource_limit(
            stream_id=stream_id,
            instrument_id=instrument_id,
            duration_ns=duration_ns,
            window=window,
            resource="source_observations",
            required=source_observation_count,
            limit=resource_budget.maximum_source_observations,
        )
        materialized_required = initial.count + source_observation_count
        _enforce_resource_limit(
            stream_id=stream_id,
            instrument_id=instrument_id,
            duration_ns=duration_ns,
            window=window,
            resource="materialized_slots",
            required=materialized_required,
            limit=resource_budget.maximum_materialized_slots,
        )
        validate_json_count(materialized_required)
    if any(type(item) is not BarObservation for item in observation_objects):
        raise TypeError("observations must contain exact BarObservation values")
    observation_snapshot = tuple(
        BarObservation(
            source_open_ns=observation.source_open_ns,
            logical_payload_sha256=observation.logical_payload_sha256,
            source_artifact_id=observation.source_artifact_id,
            repaired=observation.repaired,
        )
        for observation in observation_objects
    )
    expected = initial
    pre_listing_count = 0
    first_public_open: str | None = None
    pre_listing_first: str | None = None
    pre_listing_last: str | None = None
    evidence_id: str | None = None
    evidence_sha256: str | None = None
    public_first: int | None = None
    if first_public_bar_evidence is not None:
        evidence_context = _first_public_evidence_context(
            stream_id=stream_id,
            instrument_id=instrument_id,
            duration_ns=duration_ns,
            window=window,
            initial=initial,
            evidence=first_public_bar_evidence,
        )
        if initial.count == 0:
            raise FirstPublicEvidenceError(
                "first public evidence cannot be applied to an empty expected set",
                context=evidence_context,
            )
        public_first = int(first_public_bar_evidence.first_public_open_ns)
        if public_first % duration:
            raise FirstPublicEvidenceError(
                "first public open is not duration-aligned",
                context=evidence_context,
            )
        if initial.first_open_ns is None or initial.last_open_ns is None:
            raise AssertionError("validated nonempty expected set lost its bounds")
        initial_first = int(initial.first_open_ns)
        initial_last = int(initial.last_open_ns)
        if (
            public_first >= int(window.end_exclusive_ns)
            or public_first > initial_last + duration
        ):
            raise FirstPublicEvidenceError(
                "first public open is outside the expected window slots",
                context=evidence_context,
            )
        if public_first > initial_first:
            pre_listing_count = (public_first - initial_first) // duration
            first_public_open = str(public_first)
            pre_listing_first = str(initial_first)
            pre_listing_last = str(initial_first + ((pre_listing_count - 1) * duration))
            evidence_id = first_public_bar_evidence.evidence_id
            evidence_sha256 = first_public_bar_evidence.response_sha256
            expected = expected_slot_bounds(
                start_ns=str(public_first),
                end_exclusive_ns=window.end_exclusive_ns,
                duration_ns=duration_ns,
            )

    unique: dict[int, BarObservation] = {}
    source_artifacts: dict[int, list[str]] = {}
    source_rows: dict[int, dict[str, BarObservation]] = {}
    repaired_artifacts: dict[int, list[str]] = {}
    window_start = int(window.start_ns)
    window_end = int(window.end_exclusive_ns)
    settled_through = int(window.settled_through_ns)
    for observation in observation_snapshot:
        open_ns = int(observation.source_open_ns)
        close_ns = open_ns + duration
        context = _coverage_audit_context(
            stream_id=stream_id,
            instrument_id=instrument_id,
            duration_ns=duration_ns,
            duration=duration,
            window=window,
            observations=(observation,),
        )
        if open_ns % duration:
            raise CoverageError(
                "observed source open is not duration-aligned",
                context=context,
            )
        if open_ns < window_start or close_ns > window_end:
            raise ObservedBarOutsideWindowError(
                "observed whole bar is not contained in the resolved window",
                context=context,
            )
        if close_ns > settled_through:
            raise FormingBarError(
                "observed bar is forming or not yet settled",
                context=context,
            )
        if public_first is not None and pre_listing_count and open_ns < public_first:
            if first_public_bar_evidence is None:
                raise AssertionError("public-first state lost its evidence")
            raise FirstPublicEvidenceError(
                "observed bar contradicts first-public-bar evidence",
                context=_first_public_evidence_context(
                    stream_id=stream_id,
                    instrument_id=instrument_id,
                    duration_ns=duration_ns,
                    window=window,
                    initial=initial,
                    evidence=first_public_bar_evidence,
                    conflicting_observation=observation,
                ),
            )
        previous = unique.get(open_ns)
        if previous is not None:
            if observation.source_artifact_id in source_artifacts[open_ns]:
                repeated = source_rows[open_ns][observation.source_artifact_id]
                raise CoverageError(
                    "duplicate row from the same source artifact",
                    context=_coverage_audit_context(
                        stream_id=stream_id,
                        instrument_id=instrument_id,
                        duration_ns=duration_ns,
                        duration=duration,
                        window=window,
                        observations=(repeated, observation),
                    ),
                )
            if previous.logical_payload_sha256 != observation.logical_payload_sha256:
                raise ConflictingDuplicateError(
                    f"conflicting duplicate at source_open_ns={open_ns}",
                    context=_coverage_audit_context(
                        stream_id=stream_id,
                        instrument_id=instrument_id,
                        duration_ns=duration_ns,
                        duration=duration,
                        window=window,
                        observations=(previous, observation),
                    ),
                )
            source_artifacts[open_ns].append(observation.source_artifact_id)
            source_rows[open_ns][observation.source_artifact_id] = observation
            if observation.repaired:
                repaired_artifacts[open_ns].append(observation.source_artifact_id)
            continue
        unique[open_ns] = observation
        source_artifacts[open_ns] = [observation.source_artifact_id]
        source_rows[open_ns] = {observation.source_artifact_id: observation}
        repaired_artifacts[open_ns] = []
        if observation.repaired:
            repaired_artifacts[open_ns].append(observation.source_artifact_id)

    observed_opens = tuple(sorted(unique))
    observed_set = set(observed_opens)
    missing_values: list[int] = []
    for expected_open_text in expected.iter_open_times_ns():
        expected_open = int(expected_open_text)
        if expected_open not in observed_set:
            missing_values.append(expected_open)
    missing = tuple(missing_values)
    observation_evidence = tuple(
        CanonicalObservationEvidence(
            source_open_ns=str(open_ns),
            logical_payload_sha256=unique[open_ns].logical_payload_sha256,
            source_artifact_ids=tuple(sorted(artifact_ids)),
            repaired_source_artifact_ids=tuple(sorted(repaired_artifacts[open_ns])),
        )
        for open_ns, artifact_ids in sorted(source_artifacts.items())
    )
    repaired_opens = tuple(
        int(evidence.source_open_ns)
        for evidence in observation_evidence
        if evidence.repaired_source_artifact_ids
    )
    overlap_evidence = tuple(
        IdenticalOverlapEvidence(
            source_open_ns=evidence.source_open_ns,
            logical_payload_sha256=evidence.logical_payload_sha256,
            source_artifact_ids=evidence.source_artifact_ids,
        )
        for evidence in observation_evidence
        if len(evidence.source_artifact_ids) > 1
    )
    identical_overlap_count = sum(
        evidence.overlap_count for evidence in overlap_evidence
    )
    status = CoverageStatus.QUALIFIED if not missing else CoverageStatus.INCOMPLETE
    return CoverageResult(
        schema_version=COVERAGE_RESULT_SCHEMA_VERSION,
        stream_id=stream_id,
        instrument_id=instrument_id,
        duration_ns=duration_ns,
        window_start_ns=window.start_ns,
        window_end_exclusive_ns=window.end_exclusive_ns,
        expected_first_open_ns=expected.first_open_ns,
        expected_last_open_ns=expected.last_open_ns,
        observed_first_open_ns=(str(observed_opens[0]) if observed_opens else None),
        observed_last_open_ns=(str(observed_opens[-1]) if observed_opens else None),
        expected_count=expected.count,
        observed_count=len(observed_opens),
        identical_overlap_count=identical_overlap_count,
        identical_overlap_evidence=overlap_evidence,
        observation_evidence=observation_evidence,
        repaired_count=len(repaired_opens),
        missing_count=len(missing),
        pre_listing_count=pre_listing_count,
        first_public_open_ns=first_public_open,
        pre_listing_first_open_ns=pre_listing_first,
        pre_listing_last_open_ns=pre_listing_last,
        pre_listing_evidence_id=evidence_id,
        pre_listing_response_sha256=evidence_sha256,
        repaired_open_ns=tuple(str(value) for value in repaired_opens),
        missing_open_ns=tuple(str(value) for value in missing),
        status=status,
    )


@dataclass(frozen=True)
class RemoteArtifactEstimateTarget:
    artifact_id: str
    canonical_url: str

    def __post_init__(self) -> None:
        _text(self.artifact_id, "artifact_id")
        _text(self.canonical_url, "canonical_url")


@dataclass(frozen=True)
class ExactSourceArtifact:
    """One provider-selected object with an exact positive retained length."""

    artifact_id: str
    canonical_url: str
    content_length: int

    def __post_init__(self) -> None:
        _text(self.artifact_id, "artifact_id")
        _text(self.canonical_url, "canonical_url")
        _bounded_bytes(self.content_length, "content_length", positive=True)

    def to_dict(self) -> dict[str, object]:
        return {
            "artifact_id": self.artifact_id,
            "canonical_url": self.canonical_url,
            "content_length": str(self.content_length),
        }


def _checked_sub_u64(left: int, right: int) -> int:
    left = _bounded_bytes(left, "left operand", positive=False)
    right = _bounded_bytes(right, "right operand", positive=False)
    if right > left:
        raise OverflowError("unsigned 64-bit subtraction underflow")
    return left - right


def _checked_sum_u64(values: Sequence[int]) -> int:
    total = 0
    for value in values:
        total = checked_add_u64(total, value)
    return total


def _checked_trace_bytes(
    evaluations: int,
    canonical_bytes_per_evaluation: ExactRatio,
    compression_ratio: ExactRatio,
) -> int:
    numerator = checked_mul_u64(
        checked_mul_u64(evaluations, canonical_bytes_per_evaluation.numerator),
        compression_ratio.numerator,
    )
    denominator = checked_mul_u64(
        canonical_bytes_per_evaluation.denominator,
        compression_ratio.denominator,
    )
    quotient, remainder = divmod(numerator, denominator)
    return checked_add_u64(quotient, int(remainder != 0))


@dataclass(frozen=True)
class EvidenceBasedDiskPreflightResult:
    """Versioned exact working-set result for the evidence-based formula."""

    schema_version: str
    formula_id: str
    data_requirements_id: str
    simulation_requirements_id: str
    profile_id: str
    profile_canonical_sha256: str
    selected_sources: tuple[ExactSourceArtifact, ...]
    exact_source_bytes: int
    expected_normalized_rows: int
    retained_bytes_per_row: ExactRatio
    retained_materialization_count: int
    retained_market_state_bytes: int
    market_bytes: int
    expected_actor_evaluations: int
    canonical_trace_bytes_per_evaluation: ExactRatio
    trace_compression_ratio: ExactRatio
    trace_bytes: int
    fixed_metadata_and_comparison_bytes: int
    planning_margin: ExactRatio
    variable_bytes: int
    margin_adjusted_variable_bytes: int
    working_bytes: int
    current_free_bytes: int
    minimum_free_after_bytes: int
    required_free_bytes: int
    projected_free_after_bytes: int
    status: DiskPreflightStatus

    def __post_init__(self) -> None:
        if self.schema_version != EVIDENCE_DISK_PREFLIGHT_SCHEMA_VERSION:
            raise ValueError("invalid evidence disk-preflight schema_version")
        if self.formula_id != EVIDENCE_DISK_PREFLIGHT_FORMULA_ID:
            raise ValueError("invalid evidence disk-preflight formula_id")
        require_sha256(
            self.data_requirements_id,
            field_name="data_requirements_id",
        )
        require_sha256(
            self.simulation_requirements_id,
            field_name="simulation_requirements_id",
        )
        _text(self.profile_id, "profile_id")
        require_sha256(
            self.profile_canonical_sha256,
            field_name="profile_canonical_sha256",
        )
        if type(self.selected_sources) is not tuple or not self.selected_sources:
            raise ValueError("selected_sources must be a nonempty exact tuple")
        if any(type(item) is not ExactSourceArtifact for item in self.selected_sources):
            raise TypeError("selected_sources must contain exact source artifacts")
        artifact_ids = tuple(item.artifact_id for item in self.selected_sources)
        urls = tuple(item.canonical_url for item in self.selected_sources)
        if len(set(artifact_ids)) != len(artifact_ids) or len(set(urls)) != len(urls):
            raise ValueError("selected source artifacts must be unique")
        for field_name in (
            "exact_source_bytes",
            "expected_normalized_rows",
            "retained_materialization_count",
            "retained_market_state_bytes",
            "market_bytes",
            "expected_actor_evaluations",
            "trace_bytes",
            "fixed_metadata_and_comparison_bytes",
            "variable_bytes",
            "margin_adjusted_variable_bytes",
            "working_bytes",
            "current_free_bytes",
            "minimum_free_after_bytes",
            "required_free_bytes",
            "projected_free_after_bytes",
        ):
            _bounded_bytes(getattr(self, field_name), field_name, positive=False)
        if self.expected_normalized_rows == 0:
            raise ValueError("expected_normalized_rows must be positive")
        if self.expected_actor_evaluations == 0:
            raise ValueError("expected_actor_evaluations must be positive")
        if self.retained_materialization_count == 0:
            raise ValueError("retained_materialization_count must be positive")
        if self.minimum_free_after_bytes < INHERITED_MINIMUM_FREE_AFTER_BYTES:
            raise ValueError(
                "minimum_free_after_bytes cannot lower the inherited safety floor"
            )
        for ratio, field_name in (
            (self.retained_bytes_per_row, "retained_bytes_per_row"),
            (
                self.canonical_trace_bytes_per_evaluation,
                "canonical_trace_bytes_per_evaluation",
            ),
            (self.trace_compression_ratio, "trace_compression_ratio"),
            (self.planning_margin, "planning_margin"),
        ):
            if type(ratio) is not ExactRatio:
                raise TypeError(f"{field_name} must be an exact ExactRatio")
        if self.retained_bytes_per_row.denominator != 1:
            raise ValueError("retained bytes per row must be an exact integer ratio")
        if self.planning_margin.numerator < self.planning_margin.denominator:
            raise ValueError("planning margin must be at least one")
        if type(self.status) is not DiskPreflightStatus:
            raise TypeError("status must be an exact DiskPreflightStatus")

        expected_source = _checked_sum_u64(
            tuple(item.content_length for item in self.selected_sources)
        )
        retained_rows = checked_mul_u64(
            self.expected_normalized_rows,
            self.retained_bytes_per_row.numerator,
        )
        expected_retained = checked_mul_u64(
            retained_rows,
            self.retained_materialization_count,
        )
        expected_market = checked_add_u64(expected_source, expected_retained)
        expected_trace = _checked_trace_bytes(
            self.expected_actor_evaluations,
            self.canonical_trace_bytes_per_evaluation,
            self.trace_compression_ratio,
        )
        expected_variable = checked_add_u64(expected_market, expected_trace)
        expected_margin = checked_ceil_ratio_u64(
            expected_variable,
            self.planning_margin,
        )
        expected_working = checked_add_u64(
            expected_margin,
            self.fixed_metadata_and_comparison_bytes,
        )
        expected_required = checked_add_u64(
            expected_working,
            self.minimum_free_after_bytes,
        )
        expected_projected = _checked_sub_u64(
            self.current_free_bytes,
            expected_working,
        )
        expected_values = {
            "exact_source_bytes": expected_source,
            "retained_market_state_bytes": expected_retained,
            "market_bytes": expected_market,
            "trace_bytes": expected_trace,
            "variable_bytes": expected_variable,
            "margin_adjusted_variable_bytes": expected_margin,
            "working_bytes": expected_working,
            "required_free_bytes": expected_required,
            "projected_free_after_bytes": expected_projected,
        }
        for field_name, expected in expected_values.items():
            if getattr(self, field_name) != expected:
                raise ValueError(f"{field_name} arithmetic is inconsistent")
        preserves_floor = expected_projected >= self.minimum_free_after_bytes
        if (self.status is DiskPreflightStatus.PASS) != preserves_floor:
            raise ValueError("disk preflight status does not match the inherited floor")

    def to_dict(self) -> dict[str, object]:
        def ratio(value: ExactRatio) -> dict[str, str]:
            return {
                "numerator": str(value.numerator),
                "denominator": str(value.denominator),
            }

        return {
            "schema_version": self.schema_version,
            "formula_id": self.formula_id,
            "data_requirements_id": self.data_requirements_id,
            "simulation_requirements_id": self.simulation_requirements_id,
            "profile_id": self.profile_id,
            "profile_canonical_sha256": self.profile_canonical_sha256,
            "selected_sources": [item.to_dict() for item in self.selected_sources],
            "exact_source_bytes": str(self.exact_source_bytes),
            "expected_normalized_rows": self.expected_normalized_rows,
            "retained_bytes_per_row": ratio(self.retained_bytes_per_row),
            "retained_materialization_count": self.retained_materialization_count,
            "retained_market_state_bytes": str(self.retained_market_state_bytes),
            "market_bytes": str(self.market_bytes),
            "expected_actor_evaluations": self.expected_actor_evaluations,
            "canonical_trace_bytes_per_evaluation": ratio(
                self.canonical_trace_bytes_per_evaluation
            ),
            "trace_compression_ratio": ratio(self.trace_compression_ratio),
            "trace_bytes": str(self.trace_bytes),
            "fixed_metadata_and_comparison_bytes": str(
                self.fixed_metadata_and_comparison_bytes
            ),
            "planning_margin": ratio(self.planning_margin),
            "variable_bytes": str(self.variable_bytes),
            "margin_adjusted_variable_bytes": str(self.margin_adjusted_variable_bytes),
            "working_bytes": str(self.working_bytes),
            "current_free_bytes": str(self.current_free_bytes),
            "minimum_free_after_bytes": str(self.minimum_free_after_bytes),
            "required_free_bytes": str(self.required_free_bytes),
            "projected_free_after_bytes": str(self.projected_free_after_bytes),
            "status": self.status.value,
        }


@dataclass(frozen=True)
class DiskPreflightPolicy:
    source_expansion_numerator: int
    source_expansion_denominator: int
    catalog_expansion_numerator: int
    catalog_expansion_denominator: int
    receipt_and_inventory_bytes: int
    staging_overhead_bytes: int
    final_overhead_bytes: int
    minimum_free_after_bytes: int

    def __post_init__(self) -> None:
        source_num = _bounded_bytes(
            self.source_expansion_numerator,
            "source_expansion_numerator",
            positive=True,
        )
        source_den = _bounded_bytes(
            self.source_expansion_denominator,
            "source_expansion_denominator",
            positive=True,
        )
        catalog_num = _bounded_bytes(
            self.catalog_expansion_numerator,
            "catalog_expansion_numerator",
            positive=True,
        )
        catalog_den = _bounded_bytes(
            self.catalog_expansion_denominator,
            "catalog_expansion_denominator",
            positive=True,
        )
        if source_num < source_den or catalog_num < catalog_den:
            raise ValueError("expansion ratios must be conservative and at least one")
        _bounded_bytes(
            self.receipt_and_inventory_bytes,
            "receipt_and_inventory_bytes",
            positive=False,
        )
        _bounded_bytes(
            self.staging_overhead_bytes,
            "staging_overhead_bytes",
            positive=False,
        )
        _bounded_bytes(
            self.final_overhead_bytes,
            "final_overhead_bytes",
            positive=False,
        )
        minimum_free_after = _bounded_bytes(
            self.minimum_free_after_bytes,
            "minimum_free_after_bytes",
            positive=True,
        )
        if minimum_free_after < INHERITED_MINIMUM_FREE_AFTER_BYTES:
            raise ValueError(
                "minimum_free_after_bytes cannot lower the inherited safety floor"
            )


class DiskPreflightStatus(str, Enum):
    PASS = "pass"
    INSUFFICIENT = "insufficient"


@dataclass(frozen=True)
class DiskPreflightResult:
    schema_version: str
    artifact_count: int
    remote_source_bytes: int
    expanded_working_bytes: int
    catalog_bytes: int
    receipt_and_inventory_bytes: int
    staging_overhead_bytes: int
    final_overhead_bytes: int
    staging_bytes: int
    final_generation_bytes: int
    simultaneous_peak_bytes: int
    current_free_bytes: int
    minimum_free_after_bytes: int
    projected_free_after_bytes: int
    status: DiskPreflightStatus

    def __post_init__(self) -> None:
        if (
            type(self.schema_version) is not str
            or self.schema_version != DISK_PREFLIGHT_SCHEMA_VERSION
        ):
            raise ValueError("invalid disk-preflight schema_version")
        validate_json_count(self.artifact_count)
        if self.artifact_count <= 0:
            raise ValueError("artifact_count must be positive")
        for field_name in (
            "remote_source_bytes",
            "expanded_working_bytes",
            "catalog_bytes",
            "receipt_and_inventory_bytes",
            "staging_overhead_bytes",
            "final_overhead_bytes",
            "staging_bytes",
            "final_generation_bytes",
            "simultaneous_peak_bytes",
            "current_free_bytes",
            "minimum_free_after_bytes",
            "projected_free_after_bytes",
        ):
            _bounded_bytes(getattr(self, field_name), field_name, positive=False)
        if type(self.status) is not DiskPreflightStatus:
            raise TypeError("status must be an exact DiskPreflightStatus")
        if self.minimum_free_after_bytes < INHERITED_MINIMUM_FREE_AFTER_BYTES:
            raise ValueError(
                "minimum_free_after_bytes cannot lower the inherited safety floor"
            )
        if self.remote_source_bytes <= 0:
            raise ValueError("remote_source_bytes must be positive")
        if self.expanded_working_bytes < self.remote_source_bytes:
            raise ValueError("expanded_working_bytes must be conservative")
        if self.catalog_bytes < self.expanded_working_bytes:
            raise ValueError("catalog_bytes must be conservative")
        expected_staging = (
            self.remote_source_bytes
            + self.expanded_working_bytes
            + self.catalog_bytes
            + self.receipt_and_inventory_bytes
            + self.staging_overhead_bytes
        )
        expected_final = (
            self.remote_source_bytes
            + self.catalog_bytes
            + self.receipt_and_inventory_bytes
            + self.final_overhead_bytes
        )
        if self.staging_bytes != expected_staging:
            raise ValueError("staging_bytes arithmetic is inconsistent")
        if self.final_generation_bytes != expected_final:
            raise ValueError("final_generation_bytes arithmetic is inconsistent")
        if (
            self.simultaneous_peak_bytes
            != self.staging_bytes + self.final_generation_bytes
        ):
            raise ValueError("simultaneous_peak_bytes arithmetic is inconsistent")
        expected_projected = max(
            0, self.current_free_bytes - self.simultaneous_peak_bytes
        )
        if self.projected_free_after_bytes != expected_projected:
            raise ValueError("projected_free_after_bytes arithmetic is inconsistent")
        preserves_floor = self.current_free_bytes >= (
            self.simultaneous_peak_bytes + self.minimum_free_after_bytes
        )
        if (self.status is DiskPreflightStatus.PASS) != preserves_floor:
            raise ValueError(
                "disk preflight status does not match the configured floor"
            )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "artifact_count": self.artifact_count,
            "remote_source_bytes": str(self.remote_source_bytes),
            "expanded_working_bytes": str(self.expanded_working_bytes),
            "catalog_bytes": str(self.catalog_bytes),
            "receipt_and_inventory_bytes": str(self.receipt_and_inventory_bytes),
            "staging_overhead_bytes": str(self.staging_overhead_bytes),
            "final_overhead_bytes": str(self.final_overhead_bytes),
            "staging_bytes": str(self.staging_bytes),
            "final_generation_bytes": str(self.final_generation_bytes),
            "simultaneous_peak_bytes": str(self.simultaneous_peak_bytes),
            "current_free_bytes": str(self.current_free_bytes),
            "minimum_free_after_bytes": str(self.minimum_free_after_bytes),
            "projected_free_after_bytes": str(self.projected_free_after_bytes),
            "status": self.status.value,
        }


class DiskPreflightError(RuntimeError):
    """Base refusal for an unprovable or unsafe disk estimate."""


class DiskMeasurementError(DiskPreflightError):
    def __init__(
        self,
        *,
        dependency: str,
        artifact_id: str | None = None,
    ) -> None:
        if dependency not in ("head", "free"):
            raise ValueError("unknown disk measurement dependency")
        if artifact_id is not None:
            _text(artifact_id, "artifact_id")
        self.dependency = dependency
        self.artifact_id = artifact_id
        target = f" for {artifact_id}" if artifact_id is not None else ""
        super().__init__(f"{dependency} disk measurement failed{target}")


class UnknownContentLengthError(DiskPreflightError):
    pass


class InsufficientDiskSpaceError(DiskPreflightError):
    def __init__(
        self,
        result: DiskPreflightResult | EvidenceBasedDiskPreflightResult,
    ) -> None:
        self.result = result
        if isinstance(result, DiskPreflightResult):
            required = _checked_sum(
                result.simultaneous_peak_bytes,
                result.minimum_free_after_bytes,
            )
        elif isinstance(result, EvidenceBasedDiskPreflightResult):
            required = result.required_free_bytes
        else:
            raise TypeError("result must be an exact disk preflight result")
        super().__init__(
            "disk preflight cannot preserve the post-run floor: "
            f"free={result.current_free_bytes}, required={required}"
        )


def run_evidence_based_disk_preflight(
    *,
    selected_sources: Sequence[ExactSourceArtifact],
    expected_normalized_rows: int,
    expected_actor_evaluations: int,
    data_requirements_id: str,
    simulation_requirements_id: str,
    profile: StorageObservationProfile,
    current_free_bytes: int,
    minimum_free_after_bytes: int,
) -> EvidenceBasedDiskPreflightResult:
    """Apply the reviewed exact-source, profile-based working-set formula."""

    if type(selected_sources) not in (tuple, list):
        raise TypeError("selected_sources must be an exact tuple or list")
    if not selected_sources:
        raise ValueError("selected_sources cannot be empty")
    if any(type(item) is not ExactSourceArtifact for item in selected_sources):
        raise TypeError("selected_sources must contain exact source artifacts")
    selected_snapshot = tuple(
        ExactSourceArtifact(
            artifact_id=item.artifact_id,
            canonical_url=item.canonical_url,
            content_length=item.content_length,
        )
        for item in selected_sources
    )
    artifact_ids = tuple(item.artifact_id for item in selected_snapshot)
    urls = tuple(item.canonical_url for item in selected_snapshot)
    if len(set(artifact_ids)) != len(artifact_ids) or len(set(urls)) != len(urls):
        raise ValueError("selected source artifacts must be unique")
    rows = _bounded_bytes(
        expected_normalized_rows,
        "expected_normalized_rows",
        positive=True,
    )
    evaluations = _bounded_bytes(
        expected_actor_evaluations,
        "expected_actor_evaluations",
        positive=True,
    )
    data_id = require_sha256(
        data_requirements_id,
        field_name="data_requirements_id",
    )
    simulation_id = require_sha256(
        simulation_requirements_id,
        field_name="simulation_requirements_id",
    )
    if type(profile) is not StorageObservationProfile:
        raise TypeError("profile must be an exact StorageObservationProfile")
    if profile.schema_version != STORAGE_PROFILE_SCHEMA_VERSION:
        raise ValueError("storage profile schema_version is invalid")
    profile_id = _text(profile.profile_id, "profile_id")
    profile_sha256 = require_sha256(
        profile.canonical_sha256,
        field_name="profile canonical_sha256",
    )
    for ratio, field_name in (
        (profile.retained_bytes_per_row, "retained_bytes_per_row"),
        (
            profile.canonical_trace_bytes_per_evaluation,
            "canonical_trace_bytes_per_evaluation",
        ),
        (profile.compression_ratio, "compression_ratio"),
        (profile.planning_margin, "planning_margin"),
    ):
        if type(ratio) is not ExactRatio:
            raise TypeError(f"{field_name} must be an exact ExactRatio")
    retained_ratio = ExactRatio(
        profile.retained_bytes_per_row.numerator,
        profile.retained_bytes_per_row.denominator,
    )
    if retained_ratio.denominator != 1:
        raise ValueError("retained bytes per row must be an exact integer ratio")
    materializations = _bounded_bytes(
        profile.retained_materialization_count,
        "retained_materialization_count",
        positive=True,
    )
    canonical_trace_ratio = ExactRatio(
        profile.canonical_trace_bytes_per_evaluation.numerator,
        profile.canonical_trace_bytes_per_evaluation.denominator,
    )
    compression_ratio = ExactRatio(
        profile.compression_ratio.numerator,
        profile.compression_ratio.denominator,
    )
    planning_margin = ExactRatio(
        profile.planning_margin.numerator,
        profile.planning_margin.denominator,
    )
    if planning_margin.numerator < planning_margin.denominator:
        raise ValueError("planning margin must be at least one")
    fixed = _bounded_bytes(
        profile.fixed_evidence_bytes,
        "fixed_metadata_and_comparison_bytes",
        positive=False,
    )
    measured_free = _bounded_bytes(
        current_free_bytes,
        "current_free_bytes",
        positive=False,
    )
    floor = _bounded_bytes(
        minimum_free_after_bytes,
        "minimum_free_after_bytes",
        positive=True,
    )
    if floor < INHERITED_MINIMUM_FREE_AFTER_BYTES:
        raise ValueError(
            "minimum_free_after_bytes cannot lower the inherited safety floor"
        )

    source = _checked_sum_u64(tuple(item.content_length for item in selected_snapshot))
    retained = checked_mul_u64(
        checked_mul_u64(rows, retained_ratio.numerator),
        materializations,
    )
    market = checked_add_u64(source, retained)
    trace = _checked_trace_bytes(
        evaluations,
        canonical_trace_ratio,
        compression_ratio,
    )
    variable = checked_add_u64(market, trace)
    margin_adjusted = checked_ceil_ratio_u64(variable, planning_margin)
    working = checked_add_u64(margin_adjusted, fixed)
    required = checked_add_u64(working, floor)
    projected = _checked_sub_u64(measured_free, working)
    status = (
        DiskPreflightStatus.PASS
        if projected >= floor
        else DiskPreflightStatus.INSUFFICIENT
    )
    result = EvidenceBasedDiskPreflightResult(
        schema_version=EVIDENCE_DISK_PREFLIGHT_SCHEMA_VERSION,
        formula_id=EVIDENCE_DISK_PREFLIGHT_FORMULA_ID,
        data_requirements_id=data_id,
        simulation_requirements_id=simulation_id,
        profile_id=profile_id,
        profile_canonical_sha256=profile_sha256,
        selected_sources=selected_snapshot,
        exact_source_bytes=source,
        expected_normalized_rows=rows,
        retained_bytes_per_row=retained_ratio,
        retained_materialization_count=materializations,
        retained_market_state_bytes=retained,
        market_bytes=market,
        expected_actor_evaluations=evaluations,
        canonical_trace_bytes_per_evaluation=canonical_trace_ratio,
        trace_compression_ratio=compression_ratio,
        trace_bytes=trace,
        fixed_metadata_and_comparison_bytes=fixed,
        planning_margin=planning_margin,
        variable_bytes=variable,
        margin_adjusted_variable_bytes=margin_adjusted,
        working_bytes=working,
        current_free_bytes=measured_free,
        minimum_free_after_bytes=floor,
        required_free_bytes=required,
        projected_free_after_bytes=projected,
        status=status,
    )
    if status is DiskPreflightStatus.INSUFFICIENT:
        raise InsufficientDiskSpaceError(result)
    return result


def _ceil_ratio(value: int, numerator: int, denominator: int) -> int:
    result = ((value * numerator) + denominator - 1) // denominator
    if result > MAX_U64:
        raise ValueError("disk estimate exceeds unsigned 64-bit bytes")
    return result


def _checked_sum(*values: int) -> int:
    result = sum(values)
    if result > MAX_U64:
        raise ValueError("disk estimate exceeds unsigned 64-bit bytes")
    return result


def run_disk_preflight(
    targets: Sequence[RemoteArtifactEstimateTarget],
    *,
    head_content_length: Callable[[str], int | None],
    current_free_bytes: Callable[[], int],
    policy: DiskPreflightPolicy,
) -> DiskPreflightResult:
    """Refuse work unless injected estimates preserve the configured floor."""

    if type(targets) not in (tuple, list):
        raise TypeError("targets must be an exact tuple or list")
    target_objects = tuple(targets)
    if not target_objects:
        raise ValueError("disk preflight requires at least one target")
    if any(
        type(target) is not RemoteArtifactEstimateTarget for target in target_objects
    ):
        raise TypeError("targets must contain exact estimate targets")
    if type(policy) is not DiskPreflightPolicy:
        raise TypeError("policy must be an exact DiskPreflightPolicy")
    if not callable(head_content_length) or not callable(current_free_bytes):
        raise TypeError("disk measurement dependencies must be callable")
    target_snapshot = tuple(
        (target.artifact_id, target.canonical_url) for target in target_objects
    )
    for artifact_id, canonical_url in target_snapshot:
        _text(artifact_id, "artifact_id")
        _text(canonical_url, "canonical_url")
    policy_snapshot = DiskPreflightPolicy(
        source_expansion_numerator=policy.source_expansion_numerator,
        source_expansion_denominator=policy.source_expansion_denominator,
        catalog_expansion_numerator=policy.catalog_expansion_numerator,
        catalog_expansion_denominator=policy.catalog_expansion_denominator,
        receipt_and_inventory_bytes=policy.receipt_and_inventory_bytes,
        staging_overhead_bytes=policy.staging_overhead_bytes,
        final_overhead_bytes=policy.final_overhead_bytes,
        minimum_free_after_bytes=policy.minimum_free_after_bytes,
    )
    artifact_ids = tuple(item[0] for item in target_snapshot)
    urls = tuple(item[1] for item in target_snapshot)
    if len(set(artifact_ids)) != len(artifact_ids):
        raise ValueError("duplicate artifact_id in disk estimate targets")
    if len(set(urls)) != len(urls):
        raise ValueError("duplicate canonical_url in disk estimate targets")

    lengths: list[int] = []
    for artifact_id, canonical_url in target_snapshot:
        try:
            value = head_content_length(canonical_url)
        except Exception as exc:
            raise DiskMeasurementError(
                dependency="head",
                artifact_id=artifact_id,
            ) from exc
        try:
            length = _bounded_bytes(value, "content length", positive=True)
        except (TypeError, ValueError) as exc:
            raise UnknownContentLengthError(
                f"content length unavailable for {artifact_id}: {exc}"
            ) from exc
        lengths.append(length)
    try:
        free_value = current_free_bytes()
    except Exception as exc:
        raise DiskMeasurementError(dependency="free") from exc
    try:
        measured_free = _bounded_bytes(
            free_value,
            "current_free_bytes",
            positive=False,
        )
    except (TypeError, ValueError) as exc:
        raise DiskMeasurementError(dependency="free") from exc

    remote = _checked_sum(*lengths)
    expanded = _ceil_ratio(
        remote,
        policy_snapshot.source_expansion_numerator,
        policy_snapshot.source_expansion_denominator,
    )
    catalog = _ceil_ratio(
        expanded,
        policy_snapshot.catalog_expansion_numerator,
        policy_snapshot.catalog_expansion_denominator,
    )
    staging = _checked_sum(
        remote,
        expanded,
        catalog,
        policy_snapshot.receipt_and_inventory_bytes,
        policy_snapshot.staging_overhead_bytes,
    )
    final = _checked_sum(
        remote,
        catalog,
        policy_snapshot.receipt_and_inventory_bytes,
        policy_snapshot.final_overhead_bytes,
    )
    peak = _checked_sum(staging, final)
    projected = max(0, measured_free - peak)
    status = (
        DiskPreflightStatus.PASS
        if measured_free >= peak + policy_snapshot.minimum_free_after_bytes
        else DiskPreflightStatus.INSUFFICIENT
    )
    result = DiskPreflightResult(
        schema_version=DISK_PREFLIGHT_SCHEMA_VERSION,
        artifact_count=len(target_snapshot),
        remote_source_bytes=remote,
        expanded_working_bytes=expanded,
        catalog_bytes=catalog,
        receipt_and_inventory_bytes=policy_snapshot.receipt_and_inventory_bytes,
        staging_overhead_bytes=policy_snapshot.staging_overhead_bytes,
        final_overhead_bytes=policy_snapshot.final_overhead_bytes,
        staging_bytes=staging,
        final_generation_bytes=final,
        simultaneous_peak_bytes=peak,
        current_free_bytes=measured_free,
        minimum_free_after_bytes=policy_snapshot.minimum_free_after_bytes,
        projected_free_after_bytes=projected,
        status=status,
    )
    if status is DiskPreflightStatus.INSUFFICIENT:
        raise InsufficientDiskSpaceError(result)
    return result
