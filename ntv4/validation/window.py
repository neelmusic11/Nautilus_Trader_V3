"""Deterministic UTC window resolution for validation data requests."""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from enum import Enum
import re

from .canonical import (
    MAX_U64,
    require_canonical_utc_timestamp,
    require_u64_string,
    validate_json_count,
)
from .config import WindowManifest
from .contracts import DataRequirements


RESOLVED_WINDOW_SCHEMA_VERSION = "nt-v4-validation-resolved-window/v1"
NS_PER_SECOND = 1_000_000_000

_UTC_RE = re.compile(
    r"^(?P<year>[0-9]{4})-(?P<month>[0-9]{2})-(?P<day>[0-9]{2})"
    r"T(?P<hour>[0-9]{2}):(?P<minute>[0-9]{2}):(?P<second>[0-9]{2})"
    r"(?P<fraction>\.[0-9]{1,9})?Z$"
)
_EPOCH_ORDINAL = date(1970, 1, 1).toordinal()


class WindowMode(str, Enum):
    EXPLICIT = "explicit"
    LOOKBACK = "lookback"


def _u64(value: str, field_name: str) -> int:
    try:
        require_u64_string(value)
    except (TypeError, ValueError) as exc:
        raise type(exc)(f"{field_name}: {exc}") from exc
    return int(value)


def rfc3339_utc_to_ns(value: str) -> int:
    """Convert one canonical RFC 3339 UTC instant to Unix nanoseconds."""

    try:
        require_canonical_utc_timestamp(value)
    except (TypeError, ValueError) as exc:
        raise type(exc)(f"canonical RFC 3339 UTC timestamp required: {exc}") from exc
    match = _UTC_RE.fullmatch(value)
    if match is None:  # Kept local so the conversion never depends on parser drift.
        raise ValueError("canonical RFC 3339 UTC timestamp required")
    current_date = date(
        int(match.group("year")),
        int(match.group("month")),
        int(match.group("day")),
    )
    days = current_date.toordinal() - _EPOCH_ORDINAL
    if days < 0:
        raise ValueError("UTC timestamp predates the unsigned Unix epoch")
    seconds = (
        (days * 86_400)
        + (int(match.group("hour")) * 3_600)
        + (int(match.group("minute")) * 60)
        + int(match.group("second"))
    )
    fraction = match.group("fraction")
    fractional_ns = 0
    if fraction is not None:
        fractional_ns = int(fraction[1:].ljust(9, "0"))
    result = (seconds * NS_PER_SECOND) + fractional_ns
    if result > MAX_U64:
        raise ValueError("UTC timestamp exceeds unsigned 64-bit nanoseconds")
    return result


def ns_to_rfc3339_utc(value: int) -> str:
    """Convert unsigned Unix nanoseconds to a canonical RFC 3339 UTC instant."""

    if type(value) is not int:
        raise TypeError("nanoseconds must be an exact integer")
    if not 0 <= value <= MAX_U64:
        raise ValueError("nanoseconds must fit an unsigned 64-bit integer")
    seconds, fractional_ns = divmod(value, NS_PER_SECOND)
    instant = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)
    base = instant.strftime("%Y-%m-%dT%H:%M:%S")
    if fractional_ns:
        fraction = f"{fractional_ns:09d}".rstrip("0")
        return f"{base}.{fraction}Z"
    return f"{base}Z"


def _datetime_to_canonical_utc(value: datetime) -> str:
    if type(value) is not datetime:
        raise TypeError("utc_now must return an exact datetime")
    if (
        value.tzinfo is None
        or type(value.tzinfo) is not timezone
        or value.utcoffset() != timedelta(0)
    ):
        raise ValueError("utc_now must return a canonical UTC or fixed-zero datetime")
    utc_value = value.astimezone(timezone.utc)
    base = utc_value.strftime("%Y-%m-%dT%H:%M:%S")
    if utc_value.microsecond:
        fraction = f"{utc_value.microsecond:06d}".rstrip("0")
        return f"{base}.{fraction}Z"
    return f"{base}Z"


def shift_canonical_utc_calendar_months(timestamp: str, months: int) -> str:
    """Shift one canonical UTC instant by exact calendar months with EOM clamp."""

    require_canonical_utc_timestamp(timestamp)
    if type(months) is not int:
        raise TypeError("calendar month shift must be an exact integer")
    match = _UTC_RE.fullmatch(timestamp)
    if match is None:
        raise AssertionError("validated UTC timestamp did not match internal parser")
    year = int(match.group("year"))
    month = int(match.group("month"))
    absolute_month = ((year - 1) * 12) + month - 1 + months
    if not 0 <= absolute_month < 9999 * 12:
        raise ValueError("calendar month shift is outside the supported UTC range")
    shifted_year_zero, shifted_month_zero = divmod(absolute_month, 12)
    shifted_year = shifted_year_zero + 1
    shifted_month = shifted_month_zero + 1
    day = min(
        int(match.group("day")),
        monthrange(shifted_year, shifted_month)[1],
    )
    fraction = match.group("fraction") or ""
    return (
        f"{shifted_year:04d}-{shifted_month:02d}-{day:02d}"
        f"T{match.group('hour')}:{match.group('minute')}:{match.group('second')}"
        f"{fraction}Z"
    )


def _subtract_calendar_year(timestamp: str) -> str:
    return shift_canonical_utc_calendar_months(timestamp, -12)


@dataclass(frozen=True)
class ResolvedWindow:
    schema_version: str
    mode: WindowMode
    start_utc: str
    end_exclusive_utc: str
    start_ns: str
    end_exclusive_ns: str
    resolution_time_utc: str
    resolution_time_ns: str
    settle_buffer_seconds: int
    settled_through_ns: str
    cutoff_alignment_ns: str
    lookback: str | None

    def __post_init__(self) -> None:
        if (
            type(self.schema_version) is not str
            or self.schema_version != RESOLVED_WINDOW_SCHEMA_VERSION
        ):
            raise ValueError("invalid resolved-window schema_version")
        if type(self.mode) is not WindowMode:
            raise TypeError("mode must be an exact WindowMode")
        start = _u64(self.start_ns, "start_ns")
        end = _u64(self.end_exclusive_ns, "end_exclusive_ns")
        resolution = _u64(self.resolution_time_ns, "resolution_time_ns")
        settled = _u64(self.settled_through_ns, "settled_through_ns")
        alignment = _u64(self.cutoff_alignment_ns, "cutoff_alignment_ns")
        if alignment <= 0:
            raise ValueError("cutoff_alignment_ns must be positive")
        validate_json_count(self.settle_buffer_seconds)
        if rfc3339_utc_to_ns(self.start_utc) != start:
            raise ValueError("start_utc and start_ns disagree")
        if rfc3339_utc_to_ns(self.end_exclusive_utc) != end:
            raise ValueError("end_exclusive_utc and end_exclusive_ns disagree")
        if rfc3339_utc_to_ns(self.resolution_time_utc) != resolution:
            raise ValueError("resolution_time_utc and resolution_time_ns disagree")
        buffer_ns = self.settle_buffer_seconds * NS_PER_SECOND
        if resolution < buffer_ns or resolution - buffer_ns != settled:
            raise ValueError("settled_through_ns does not match resolution and buffer")
        if start >= end:
            raise ValueError("start must be before end_exclusive")
        if end % alignment:
            raise ValueError("end_exclusive must satisfy cutoff alignment")
        if self.mode is WindowMode.EXPLICIT:
            if self.lookback is not None:
                raise ValueError("explicit window cannot retain a lookback")
            if start % alignment:
                raise ValueError("explicit start must satisfy cutoff alignment")
        else:
            if type(self.lookback) is not str:
                raise TypeError("lookback must be an exact string")
            if self.lookback != "P1Y":
                raise ValueError("lookback mode requires P1Y")
            expected_end = (settled // alignment) * alignment
            if end != expected_end:
                raise ValueError(
                    "lookback end_exclusive must equal the settled aligned cutoff"
                )
            if _subtract_calendar_year(self.end_exclusive_utc) != self.start_utc:
                raise ValueError("lookback start is not one calendar year before end")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "mode": self.mode.value,
            "start_utc": self.start_utc,
            "end_exclusive_utc": self.end_exclusive_utc,
            "start_ns": self.start_ns,
            "end_exclusive_ns": self.end_exclusive_ns,
            "resolution_time_utc": self.resolution_time_utc,
            "resolution_time_ns": self.resolution_time_ns,
            "settle_buffer_seconds": self.settle_buffer_seconds,
            "settled_through_ns": self.settled_through_ns,
            "cutoff_alignment_ns": self.cutoff_alignment_ns,
            "lookback": self.lookback,
        }


def resolve_window(
    manifest: WindowManifest,
    requirements: DataRequirements,
    *,
    utc_now: Callable[[], datetime],
) -> ResolvedWindow:
    """Resolve an explicit or calendar-lookback window exactly once."""

    if type(manifest) is not WindowManifest:
        raise TypeError("manifest must be an exact WindowManifest")
    if type(requirements) is not DataRequirements:
        raise TypeError("requirements must be an exact DataRequirements")
    if not callable(utc_now):
        raise TypeError("utc_now must be callable")

    manifest_snapshot = WindowManifest(
        start=manifest.start,
        end_exclusive=manifest.end_exclusive,
        lookback=manifest.lookback,
        timezone=manifest.timezone,
        end_policy=manifest.end_policy,
        settle_buffer_seconds=manifest.settle_buffer_seconds,
    )
    alignment_text = requirements.cutoff_alignment_ns
    alignment = _u64(alignment_text, "cutoff_alignment_ns")
    if alignment <= 0:
        raise ValueError("cutoff_alignment_ns must be positive")

    has_start = manifest_snapshot.start is not None
    has_end = manifest_snapshot.end_exclusive is not None
    has_lookback = manifest_snapshot.lookback is not None
    explicit_mode = has_start and has_end and not has_lookback
    lookback_mode = not has_start and not has_end and has_lookback
    if not (explicit_mode or lookback_mode):
        raise ValueError(
            "exactly one window mode is required; explicit and lookback are "
            "mutually exclusive"
        )

    resolution_time_utc = _datetime_to_canonical_utc(utc_now())
    resolution_time_ns = rfc3339_utc_to_ns(resolution_time_utc)
    buffer_ns = manifest_snapshot.settle_buffer_seconds * NS_PER_SECOND
    if buffer_ns > resolution_time_ns:
        raise ValueError("settle buffer predates the supported epoch")
    settled_through_ns = resolution_time_ns - buffer_ns

    if explicit_mode:
        if manifest_snapshot.start is None or manifest_snapshot.end_exclusive is None:
            raise AssertionError("validated explicit mode lost a boundary")
        start_utc = manifest_snapshot.start
        end_exclusive_utc = manifest_snapshot.end_exclusive
        start_ns = rfc3339_utc_to_ns(start_utc)
        end_exclusive_ns = rfc3339_utc_to_ns(end_exclusive_utc)
        if start_ns % alignment or end_exclusive_ns % alignment:
            raise ValueError("explicit boundaries must satisfy cutoff alignment")
        if start_ns >= end_exclusive_ns:
            raise ValueError("start must be before end_exclusive")
        mode = WindowMode.EXPLICIT
        lookback = None
    else:
        if manifest_snapshot.lookback != "P1Y":
            raise ValueError("the supported calendar lookback is P1Y")
        end_exclusive_ns = (settled_through_ns // alignment) * alignment
        end_exclusive_utc = ns_to_rfc3339_utc(end_exclusive_ns)
        start_utc = _subtract_calendar_year(end_exclusive_utc)
        start_ns = rfc3339_utc_to_ns(start_utc)
        if start_ns >= end_exclusive_ns:
            raise ValueError("resolved calendar lookback is empty")
        mode = WindowMode.LOOKBACK
        lookback = manifest_snapshot.lookback

    return ResolvedWindow(
        schema_version=RESOLVED_WINDOW_SCHEMA_VERSION,
        mode=mode,
        start_utc=start_utc,
        end_exclusive_utc=end_exclusive_utc,
        start_ns=str(start_ns),
        end_exclusive_ns=str(end_exclusive_ns),
        resolution_time_utc=resolution_time_utc,
        resolution_time_ns=str(resolution_time_ns),
        settle_buffer_seconds=manifest_snapshot.settle_buffer_seconds,
        settled_through_ns=str(settled_through_ns),
        cutoff_alignment_ns=str(alignment),
        lookback=lookback,
    )
