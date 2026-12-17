from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import importlib
from types import ModuleType
from zoneinfo import ZoneInfo

import pytest

from ntv4.validation.config import WindowManifest
from ntv4.validation.contracts import (
    DATA_REQUIREMENTS_SCHEMA_VERSION,
    DataRequirements,
    DataStreamWarmup,
    InstrumentRole,
    InstrumentSelector,
    MarketType,
    StrategyExtensionPayload,
    StreamKind,
    StreamRequirement,
)


NS_PER_SECOND = 1_000_000_000


class TextSubclass(str):
    pass


def _window_module() -> ModuleType:
    try:
        return importlib.import_module("ntv4.validation.window")
    except ModuleNotFoundError as exc:
        pytest.fail(f"configurable window module is not implemented: {exc}")


def _requirements(*, duration_ns: int, cutoff_alignment_ns: int) -> DataRequirements:
    selector = InstrumentSelector.create(
        instrument_key="asset_eur",
        roles=(InstrumentRole.TRADABLE,),
        selector_schema_version="fixture-selector/v1",
        selector_payload={"instrument_code": "ASSET-EUR"},
    )
    stream = StreamRequirement(
        stream_id="asset_eur_bars",
        instrument_key="asset_eur",
        data_kind=StreamKind.BAR,
        duration_ns=str(duration_ns),
        price_type="last",
        aggregation_type="external",
        required_provider_capability_id="fixture-candles/v1",
    )
    return DataRequirements(
        schema_version=DATA_REQUIREMENTS_SCHEMA_VERSION,
        strategy_adapter_id="fixture_strategy/v1",
        source_binding_id="binding:fixture-window-v1",
        provider_adapter_id="fixture_public/v1",
        provider_capability_id="fixture-candles/v1",
        venue="XEUR",
        market_type=MarketType.SPOT,
        instrument_selectors=(selector,),
        streams=(stream,),
        warmup=(
            DataStreamWarmup(
                stream_id="asset_eur_bars",
                minimum_observations=2,
                max_staleness_ns=str(duration_ns * 2),
            ),
        ),
        cutoff_alignment_ns=str(cutoff_alignment_ns),
        required_metadata_field_ids=("price_precision",),
        strategy_extension=StrategyExtensionPayload.create(
            schema_version="fixture-window-extension/v1",
            payload={"fixture": "window"},
        ),
    )


def _manifest(
    *,
    start: str | None,
    end_exclusive: str | None,
    lookback: str | None,
    settle_buffer_seconds: int = 5,
) -> WindowManifest:
    return WindowManifest(
        start=start,
        end_exclusive=end_exclusive,
        lookback=lookback,
        timezone="UTC",
        end_policy="last_fully_closed_bar",
        settle_buffer_seconds=settle_buffer_seconds,
    )


@pytest.mark.parametrize(
    ("start", "end_exclusive", "lookback"),
    (
        ("2026-01-01T00:00:00Z", "2026-02-01T00:00:00Z", "P1Y"),
        ("2026-01-01T00:00:00Z", None, None),
        (None, "2026-02-01T00:00:00Z", None),
        (None, None, None),
    ),
)
def test_explicit_and_lookback_modes_are_strictly_mutually_exclusive(
    start: str | None,
    end_exclusive: str | None,
    lookback: str | None,
) -> None:
    module = _window_module()
    requirements = _requirements(
        duration_ns=900 * NS_PER_SECOND,
        cutoff_alignment_ns=900 * NS_PER_SECOND,
    )

    with pytest.raises(ValueError, match="exactly one|mutually exclusive|mode"):
        module.resolve_window(
            _manifest(
                start=start,
                end_exclusive=end_exclusive,
                lookback=lookback,
            ),
            requirements,
            utc_now=lambda: datetime(2026, 3, 1, tzinfo=timezone.utc),
        )


def test_explicit_mode_accepts_configurable_aligned_utc_dates() -> None:
    module = _window_module()
    alignment = 900 * NS_PER_SECOND
    requirements = _requirements(
        duration_ns=alignment,
        cutoff_alignment_ns=alignment,
    )
    calls = 0

    def utc_now() -> datetime:
        nonlocal calls
        calls += 1
        return datetime(2026, 3, 1, 12, 30, tzinfo=timezone.utc)

    resolved = module.resolve_window(
        _manifest(
            start="2025-11-15T06:30:00Z",
            end_exclusive="2026-02-20T19:45:00Z",
            lookback=None,
            settle_buffer_seconds=11,
        ),
        requirements,
        utc_now=utc_now,
    )

    assert calls == 1
    assert resolved.mode is module.WindowMode.EXPLICIT
    assert resolved.start_utc == "2025-11-15T06:30:00Z"
    assert resolved.end_exclusive_utc == "2026-02-20T19:45:00Z"
    assert resolved.resolution_time_utc == "2026-03-01T12:30:00Z"
    assert resolved.cutoff_alignment_ns == str(alignment)
    assert resolved.settle_buffer_seconds == 11
    assert resolved.lookback is None


def test_explicit_mode_requires_utc_rfc3339_and_cutoff_aligned_boundaries() -> None:
    module = _window_module()
    alignment = 900 * NS_PER_SECOND
    requirements = _requirements(
        duration_ns=alignment,
        cutoff_alignment_ns=alignment,
    )

    for invalid in (
        "2026-01-01T00:00:00+00:00",
        "2026-01-01 00:00:00Z",
        "2026-01-01T00:00:00z",
        "2026-01-01T00:00:00.0000000000Z",
    ):
        with pytest.raises(ValueError, match="RFC 3339 UTC|canonical"):
            module.rfc3339_utc_to_ns(invalid)

    with pytest.raises(ValueError, match="cutoff alignment"):
        module.resolve_window(
            _manifest(
                start="2026-01-01T00:01:00Z",
                end_exclusive="2026-01-01T01:00:00Z",
                lookback=None,
            ),
            requirements,
            utc_now=lambda: datetime(2026, 1, 2, tzinfo=timezone.utc),
        )

    with pytest.raises(ValueError, match="start.*end_exclusive"):
        module.resolve_window(
            _manifest(
                start="2026-01-01T01:00:00Z",
                end_exclusive="2026-01-01T01:00:00Z",
                lookback=None,
            ),
            requirements,
            utc_now=lambda: datetime(2026, 1, 2, tzinfo=timezone.utc),
        )


def test_p1y_resolution_captures_time_once_and_clamps_february_29() -> None:
    module = _window_module()
    alignment = 900 * NS_PER_SECOND
    requirements = _requirements(
        duration_ns=alignment,
        cutoff_alignment_ns=alignment,
    )
    calls = 0

    def utc_now() -> datetime:
        nonlocal calls
        calls += 1
        return datetime(2028, 2, 29, 0, 0, 5, tzinfo=timezone.utc)

    resolved = module.resolve_window(
        _manifest(
            start=None,
            end_exclusive=None,
            lookback="P1Y",
            settle_buffer_seconds=5,
        ),
        requirements,
        utc_now=utc_now,
    )

    assert calls == 1
    assert resolved.mode is module.WindowMode.LOOKBACK
    assert resolved.resolution_time_utc == "2028-02-29T00:00:05Z"
    assert resolved.end_exclusive_utc == "2028-02-29T00:00:00Z"
    assert resolved.start_utc == "2027-02-28T00:00:00Z"
    assert resolved.lookback == "P1Y"
    assert int(resolved.settled_through_ns) == int(resolved.end_exclusive_ns)
    with pytest.raises(TypeError, match="lookback"):
        replace(resolved, lookback=TextSubclass("P1Y"))


@pytest.mark.parametrize(
    ("start_utc", "end_utc"),
    (
        ("2025-02-28T23:45:00Z", "2026-02-28T23:45:00Z"),
        ("2025-03-01T00:15:00Z", "2026-03-01T00:15:00Z"),
    ),
)
def test_lookback_receipt_requires_the_exact_settled_aligned_cutoff(
    start_utc: str,
    end_utc: str,
) -> None:
    module = _window_module()
    alignment = 900 * NS_PER_SECOND
    resolved = module.resolve_window(
        _manifest(
            start=None,
            end_exclusive=None,
            lookback="P1Y",
            settle_buffer_seconds=5,
        ),
        _requirements(
            duration_ns=alignment,
            cutoff_alignment_ns=alignment,
        ),
        utc_now=lambda: datetime(2026, 3, 1, 0, 0, 5, tzinfo=timezone.utc),
    )

    assert resolved.end_exclusive_utc == "2026-03-01T00:00:00Z"
    with pytest.raises(ValueError, match="settled|cutoff|aligned"):
        replace(
            resolved,
            start_utc=start_utc,
            start_ns=str(module.rfc3339_utc_to_ns(start_utc)),
            end_exclusive_utc=end_utc,
            end_exclusive_ns=str(module.rfc3339_utc_to_ns(end_utc)),
        )


def test_lookback_uses_requirements_cutoff_and_settle_buffer_exactly() -> None:
    module = _window_module()
    alignment = 420 * NS_PER_SECOND
    requirements = _requirements(
        duration_ns=1_260 * NS_PER_SECOND,
        cutoff_alignment_ns=alignment,
    )
    captured = datetime(2026, 7, 2, 12, 8, 2, 123456, tzinfo=timezone.utc)

    resolved = module.resolve_window(
        _manifest(
            start=None,
            end_exclusive=None,
            lookback="P1Y",
            settle_buffer_seconds=3,
        ),
        requirements,
        utc_now=lambda: captured,
    )

    resolution_ns = module.rfc3339_utc_to_ns("2026-07-02T12:08:02.123456Z")
    settled_ns = resolution_ns - (3 * NS_PER_SECOND)
    expected_end_ns = (settled_ns // alignment) * alignment
    assert int(resolved.resolution_time_ns) == resolution_ns
    assert int(resolved.settled_through_ns) == settled_ns
    assert int(resolved.end_exclusive_ns) == expected_end_ns
    assert int(resolved.end_exclusive_ns) % alignment == 0


def test_resolution_rejects_non_utc_or_non_datetime_clock_values() -> None:
    module = _window_module()
    alignment = 900 * NS_PER_SECOND
    requirements = _requirements(
        duration_ns=alignment,
        cutoff_alignment_ns=alignment,
    )
    manifest = _manifest(start=None, end_exclusive=None, lookback="P1Y")

    with pytest.raises(ValueError, match="UTC"):
        module.resolve_window(
            manifest,
            requirements,
            utc_now=lambda: datetime(2026, 1, 1),
        )
    with pytest.raises(TypeError, match="datetime"):
        module.resolve_window(
            manifest,
            requirements,
            utc_now=lambda: "2026-01-01T00:00:00Z",
        )


def test_resolution_rejects_seasonal_timezone_even_when_current_offset_is_zero() -> (
    None
):
    module = _window_module()
    alignment = 900 * NS_PER_SECOND
    requirements = _requirements(
        duration_ns=alignment,
        cutoff_alignment_ns=alignment,
    )
    manifest = _manifest(start=None, end_exclusive=None, lookback="P1Y")

    with pytest.raises(ValueError, match="UTC|fixed"):
        module.resolve_window(
            manifest,
            requirements,
            utc_now=lambda: datetime(
                2026,
                1,
                1,
                tzinfo=ZoneInfo("Europe/London"),
            ),
        )

    fixed_zero = timezone(timedelta(0), name="fixed-zero")
    resolved = module.resolve_window(
        manifest,
        requirements,
        utc_now=lambda: datetime(2026, 1, 1, tzinfo=fixed_zero),
    )
    assert resolved.resolution_time_utc == "2026-01-01T00:00:00Z"


def test_resolution_snapshots_manifest_and_alignment_before_clock_callback() -> None:
    module = _window_module()
    alignment = 900 * NS_PER_SECOND
    manifest = _manifest(
        start="2026-01-01T00:00:00Z",
        end_exclusive="2026-01-02T00:00:00Z",
        lookback=None,
        settle_buffer_seconds=11,
    )
    requirements = _requirements(
        duration_ns=alignment,
        cutoff_alignment_ns=alignment,
    )

    def mutating_clock() -> datetime:
        object.__setattr__(manifest, "start", None)
        object.__setattr__(manifest, "end_exclusive", None)
        object.__setattr__(manifest, "lookback", "P1Y")
        object.__setattr__(manifest, "timezone", "mutated")
        object.__setattr__(manifest, "end_policy", "mutated")
        object.__setattr__(manifest, "settle_buffer_seconds", 97)
        object.__setattr__(
            requirements,
            "cutoff_alignment_ns",
            str(420 * NS_PER_SECOND),
        )
        return datetime(2026, 1, 3, tzinfo=timezone.utc)

    resolved = module.resolve_window(
        manifest,
        requirements,
        utc_now=mutating_clock,
    )

    assert resolved.mode is module.WindowMode.EXPLICIT
    assert resolved.start_utc == "2026-01-01T00:00:00Z"
    assert resolved.end_exclusive_utc == "2026-01-02T00:00:00Z"
    assert resolved.lookback is None
    assert resolved.settle_buffer_seconds == 11
    assert resolved.cutoff_alignment_ns == str(alignment)


def test_resolved_window_has_exact_canonical_receipt_fields() -> None:
    module = _window_module()
    alignment = 900 * NS_PER_SECOND
    requirements = _requirements(
        duration_ns=alignment,
        cutoff_alignment_ns=alignment,
    )
    resolved = module.resolve_window(
        _manifest(
            start="2026-01-01T00:00:00Z",
            end_exclusive="2026-01-02T00:00:00Z",
            lookback=None,
            settle_buffer_seconds=5,
        ),
        requirements,
        utc_now=lambda: datetime(2026, 1, 3, tzinfo=timezone.utc),
    )

    assert resolved.to_dict() == {
        "schema_version": "nt-v4-validation-resolved-window/v1",
        "mode": "explicit",
        "start_utc": "2026-01-01T00:00:00Z",
        "end_exclusive_utc": "2026-01-02T00:00:00Z",
        "start_ns": str(module.rfc3339_utc_to_ns("2026-01-01T00:00:00Z")),
        "end_exclusive_ns": str(module.rfc3339_utc_to_ns("2026-01-02T00:00:00Z")),
        "resolution_time_utc": "2026-01-03T00:00:00Z",
        "resolution_time_ns": str(module.rfc3339_utc_to_ns("2026-01-03T00:00:00Z")),
        "settle_buffer_seconds": 5,
        "settled_through_ns": str(module.rfc3339_utc_to_ns("2026-01-02T23:59:55Z")),
        "cutoff_alignment_ns": str(alignment),
        "lookback": None,
    }
