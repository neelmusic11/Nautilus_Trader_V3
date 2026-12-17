"""Provider-neutral validation and canonicalization of decoded bar candidates."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .canonical import (
    MAX_U64,
    normalize_decimal_string,
    require_canonical_decimal,
    require_sha256,
    require_u64_string,
    validate_json_count,
)
from .registry import validate_registry_id


NORMALIZED_BAR_SCHEMA_VERSION = "nt-v4-validation-normalized-bar/v1"


def _text(value: object, field_name: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field_name} must be a nonempty exact string")
    return value


def _u64(value: str, field_name: str, *, positive: bool = False) -> int:
    try:
        require_u64_string(value)
    except (TypeError, ValueError) as exc:
        raise type(exc)(f"{field_name}: {exc}") from exc
    parsed = int(value)
    if positive and parsed == 0:
        raise ValueError(f"{field_name} must be positive")
    return parsed


def _canonical_decimal(value: str, field_name: str) -> Decimal:
    try:
        require_canonical_decimal(value)
    except (TypeError, ValueError) as exc:
        raise type(exc)(f"{field_name}: {exc}") from exc
    return Decimal(value)


@dataclass(frozen=True)
class ProviderBarCandidate:
    """A provider-decoded common candidate; no provider token is interpreted here."""

    data_requirements_id: str
    provider_adapter_id: str
    instrument_id: str
    venue: str
    market_type: str
    bar_interval_ns: str
    source_open_ns: str
    source_close_inclusive_ns: str
    source_unit_ns: str
    open: str
    high: str
    low: str
    close: str
    volume: str
    source_artifact_id: str
    source_row_number: int

    def __post_init__(self) -> None:
        require_sha256(
            self.data_requirements_id,
            field_name="data_requirements_id",
        )
        validate_registry_id(self.provider_adapter_id)
        for value, field_name in (
            (self.instrument_id, "instrument_id"),
            (self.venue, "venue"),
            (self.market_type, "market_type"),
            (self.source_artifact_id, "source_artifact_id"),
        ):
            _text(value, field_name)
        _u64(self.bar_interval_ns, "bar_interval_ns", positive=True)
        _u64(self.source_open_ns, "source_open_ns")
        _u64(
            self.source_close_inclusive_ns,
            "source_close_inclusive_ns",
        )
        _u64(self.source_unit_ns, "source_unit_ns", positive=True)
        for value, field_name in (
            (self.open, "open"),
            (self.high, "high"),
            (self.low, "low"),
            (self.close, "close"),
            (self.volume, "volume"),
        ):
            _text(value, field_name)
            try:
                normalize_decimal_string(value)
            except (TypeError, ValueError) as exc:
                raise type(exc)(f"{field_name}: {exc}") from exc
        if type(self.source_row_number) is not int:
            raise TypeError("source_row_number must be an exact integer")
        validate_json_count(self.source_row_number)
        if self.source_row_number <= 0:
            raise ValueError("source_row_number must be positive")


@dataclass(frozen=True)
class NormalizedBar:
    schema_version: str
    data_requirements_id: str
    provider_adapter_id: str
    instrument_id: str
    venue: str
    market_type: str
    bar_interval_ns: str
    source_open_ns: str
    ts_event_ns: str
    ts_init_ns: str
    open: str
    high: str
    low: str
    close: str
    volume: str

    def __post_init__(self) -> None:
        if (
            type(self.schema_version) is not str
            or self.schema_version != NORMALIZED_BAR_SCHEMA_VERSION
        ):
            raise ValueError("invalid normalized-bar schema_version")
        require_sha256(
            self.data_requirements_id,
            field_name="data_requirements_id",
        )
        validate_registry_id(self.provider_adapter_id)
        for value, field_name in (
            (self.instrument_id, "instrument_id"),
            (self.venue, "venue"),
            (self.market_type, "market_type"),
        ):
            _text(value, field_name)
        duration = _u64(self.bar_interval_ns, "bar_interval_ns", positive=True)
        source_open = _u64(self.source_open_ns, "source_open_ns")
        event = _u64(self.ts_event_ns, "ts_event_ns")
        init = _u64(self.ts_init_ns, "ts_init_ns")
        if source_open + duration > MAX_U64 or event != source_open + duration:
            raise ValueError("ts_event_ns must equal source_open_ns plus duration")
        if init != event:
            raise ValueError("ts_init_ns must equal ts_event_ns")
        prices: dict[str, Decimal] = {}
        for value, field_name in (
            (self.open, "open"),
            (self.high, "high"),
            (self.low, "low"),
            (self.close, "close"),
            (self.volume, "volume"),
        ):
            prices[field_name] = _canonical_decimal(value, field_name)
        if any(prices[name] <= 0 for name in ("open", "high", "low", "close")):
            raise ValueError("OHLC prices must be positive")
        if prices["volume"] < 0:
            raise ValueError("volume must be nonnegative")
        if prices["low"] > min(prices["open"], prices["close"]):
            raise ValueError("low exceeds the open/close minimum")
        if prices["high"] < max(prices["open"], prices["close"]):
            raise ValueError("high is below the open/close maximum")
        if prices["low"] > prices["high"]:
            raise ValueError("low exceeds high")

    @property
    def row_key(self) -> tuple[str, int, int]:
        return (
            self.instrument_id,
            int(self.bar_interval_ns),
            int(self.source_open_ns),
        )

    def to_dict(self) -> dict[str, str]:
        return {
            "schema_version": self.schema_version,
            "data_requirements_id": self.data_requirements_id,
            "provider_adapter_id": self.provider_adapter_id,
            "instrument_id": self.instrument_id,
            "venue": self.venue,
            "market_type": self.market_type,
            "bar_interval_ns": self.bar_interval_ns,
            "source_open_ns": self.source_open_ns,
            "ts_event_ns": self.ts_event_ns,
            "ts_init_ns": self.ts_init_ns,
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
        }


@dataclass(frozen=True)
class BarProvenance:
    source_close_inclusive_ns: str
    source_unit_ns: str
    source_artifact_id: str
    source_row_number: int

    def __post_init__(self) -> None:
        _u64(
            self.source_close_inclusive_ns,
            "source_close_inclusive_ns",
        )
        _u64(self.source_unit_ns, "source_unit_ns", positive=True)
        _text(self.source_artifact_id, "source_artifact_id")
        if type(self.source_row_number) is not int:
            raise TypeError("source_row_number must be an exact integer")
        validate_json_count(self.source_row_number)
        if self.source_row_number <= 0:
            raise ValueError("source_row_number must be positive")

    def to_dict(self) -> dict[str, object]:
        return {
            "source_close_inclusive_ns": self.source_close_inclusive_ns,
            "source_unit_ns": self.source_unit_ns,
            "source_artifact_id": self.source_artifact_id,
            "source_row_number": self.source_row_number,
        }


@dataclass(frozen=True)
class NormalizedBarRecord:
    bar: NormalizedBar
    provenance: BarProvenance

    def __post_init__(self) -> None:
        if type(self.bar) is not NormalizedBar:
            raise TypeError("bar must be an exact NormalizedBar")
        if type(self.provenance) is not BarProvenance:
            raise TypeError("provenance must be an exact BarProvenance")


def normalize_bar_candidate(
    candidate: ProviderBarCandidate,
    *,
    settled_through_ns: str,
) -> NormalizedBarRecord:
    """Validate one provider-decoded candidate and create the logical row."""

    if type(candidate) is not ProviderBarCandidate:
        raise TypeError("candidate must be an exact ProviderBarCandidate")
    settled = _u64(settled_through_ns, "settled_through_ns")
    duration = _u64(candidate.bar_interval_ns, "bar_interval_ns", positive=True)
    source_open = _u64(candidate.source_open_ns, "source_open_ns")
    source_close = _u64(
        candidate.source_close_inclusive_ns,
        "source_close_inclusive_ns",
    )
    source_unit = _u64(candidate.source_unit_ns, "source_unit_ns", positive=True)
    if source_open % duration:
        raise ValueError("source open does not align to the bar interval")
    if source_open > MAX_U64 - duration:
        raise ValueError("bar event time exceeds unsigned 64-bit range")
    event = source_open + duration
    if source_unit > event or source_close != event - source_unit:
        raise ValueError("source inclusive close does not match the interval")
    if event > settled:
        raise ValueError("forming bar is not settled")

    normalized = {
        name: normalize_decimal_string(value)
        for name, value in (
            ("open", candidate.open),
            ("high", candidate.high),
            ("low", candidate.low),
            ("close", candidate.close),
            ("volume", candidate.volume),
        )
    }
    bar = NormalizedBar(
        schema_version=NORMALIZED_BAR_SCHEMA_VERSION,
        data_requirements_id=candidate.data_requirements_id,
        provider_adapter_id=candidate.provider_adapter_id,
        instrument_id=candidate.instrument_id,
        venue=candidate.venue,
        market_type=candidate.market_type,
        bar_interval_ns=candidate.bar_interval_ns,
        source_open_ns=candidate.source_open_ns,
        ts_event_ns=str(event),
        ts_init_ns=str(event),
        open=normalized["open"],
        high=normalized["high"],
        low=normalized["low"],
        close=normalized["close"],
        volume=normalized["volume"],
    )
    return NormalizedBarRecord(
        bar=bar,
        provenance=BarProvenance(
            source_close_inclusive_ns=candidate.source_close_inclusive_ns,
            source_unit_ns=candidate.source_unit_ns,
            source_artifact_id=candidate.source_artifact_id,
            source_row_number=candidate.source_row_number,
        ),
    )


def normalize_artifact_candidates(
    candidates: tuple[ProviderBarCandidate, ...] | list[ProviderBarCandidate],
    *,
    settled_through_ns: str,
) -> tuple[NormalizedBarRecord, ...]:
    """Normalize one artifact while enforcing its declared row order."""

    if type(candidates) not in (tuple, list):
        raise TypeError("candidates must be an exact tuple or list")
    results: list[NormalizedBarRecord] = []
    previous_open: int | None = None
    previous_row_number: int | None = None
    artifact_id: str | None = None
    for candidate in candidates:
        if type(candidate) is not ProviderBarCandidate:
            raise TypeError("candidate must be an exact ProviderBarCandidate")
        if artifact_id is None:
            artifact_id = candidate.source_artifact_id
        elif candidate.source_artifact_id != artifact_id:
            raise ValueError("artifact candidate set contains multiple artifacts")
        source_open = int(candidate.source_open_ns)
        if previous_open is not None and source_open <= previous_open:
            raise ValueError("artifact source rows are not strictly monotonic")
        if (
            previous_row_number is not None
            and candidate.source_row_number <= previous_row_number
        ):
            raise ValueError("artifact source row numbers are not strictly ordered")
        results.append(
            normalize_bar_candidate(
                candidate,
                settled_through_ns=settled_through_ns,
            )
        )
        previous_open = source_open
        previous_row_number = candidate.source_row_number
    return tuple(results)


__all__ = [
    "BarProvenance",
    "NORMALIZED_BAR_SCHEMA_VERSION",
    "NormalizedBar",
    "NormalizedBarRecord",
    "ProviderBarCandidate",
    "normalize_artifact_candidates",
    "normalize_bar_candidate",
]
