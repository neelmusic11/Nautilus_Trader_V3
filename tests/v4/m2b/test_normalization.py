from __future__ import annotations

from dataclasses import replace
import importlib
from types import ModuleType

import pytest


DURATION_NS = 300_000_000_000
OPEN_NS = 1_735_689_600_000_000_000


def _module(name: str) -> ModuleType:
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError as exc:
        pytest.fail(f"Task 5 module is not implemented: {exc}")


def _candidate(**overrides: object) -> object:
    normalization = _module("ntv4.validation.normalization")
    values: dict[str, object] = {
        "data_requirements_id": "a" * 64,
        "provider_adapter_id": "fixture_public/v2",
        "instrument_id": "SOL-EUR.XEUR",
        "venue": "XEUR",
        "market_type": "spot",
        "bar_interval_ns": str(DURATION_NS),
        "source_open_ns": str(OPEN_NS),
        "source_close_inclusive_ns": str(OPEN_NS + DURATION_NS - 1_000_000),
        "source_unit_ns": "1000000",
        "open": "100.00",
        "high": "102.00",
        "low": "99.50",
        "close": "101.25",
        "volume": "3.500",
        "source_artifact_id": "fixture:bars-1",
        "source_row_number": 1,
    }
    values.update(overrides)
    return normalization.ProviderBarCandidate(**values)


def test_binance_adapter_detects_documented_ms_and_us_units_exactly() -> None:
    provider = _module("ntv4.validation.providers.binance_spot_public")
    millis = provider.detect_archive_timestamps(
        "1704067200000",
        "1704067499999",
    )
    micros = provider.detect_archive_timestamps(
        "1735689600000000",
        "1735689899999999",
    )

    assert millis.source_unit_ns == "1000000"
    assert millis.source_open_ns == "1704067200000000000"
    assert millis.source_close_inclusive_ns == "1704067499999000000"
    assert micros.source_unit_ns == "1000"
    assert micros.source_open_ns == "1735689600000000000"
    assert micros.source_close_inclusive_ns == "1735689899999999000"

    with pytest.raises(ValueError, match="agree|unit"):
        provider.detect_archive_timestamps(
            "1704067200000",
            "1735689899999999",
        )
    for implausible in ("1735689600", "17356896000000", "-1", "+1"):
        with pytest.raises(ValueError, match="timestamp|unit|epoch"):
            provider.detect_archive_timestamps(implausible, implausible)


def test_normalizer_builds_exact_close_exclusive_logical_row_and_provenance() -> None:
    normalization = _module("ntv4.validation.normalization")
    result = normalization.normalize_bar_candidate(
        _candidate(),
        settled_through_ns=str(OPEN_NS + DURATION_NS),
    )

    assert result.bar.to_dict() == {
        "schema_version": "nt-v4-validation-normalized-bar/v1",
        "data_requirements_id": "a" * 64,
        "provider_adapter_id": "fixture_public/v2",
        "instrument_id": "SOL-EUR.XEUR",
        "venue": "XEUR",
        "market_type": "spot",
        "bar_interval_ns": str(DURATION_NS),
        "source_open_ns": str(OPEN_NS),
        "ts_event_ns": str(OPEN_NS + DURATION_NS),
        "ts_init_ns": str(OPEN_NS + DURATION_NS),
        "open": "100",
        "high": "102",
        "low": "99.5",
        "close": "101.25",
        "volume": "3.5",
    }
    assert result.provenance.to_dict() == {
        "source_close_inclusive_ns": str(OPEN_NS + DURATION_NS - 1_000_000),
        "source_unit_ns": "1000000",
        "source_artifact_id": "fixture:bars-1",
        "source_row_number": 1,
    }


@pytest.mark.parametrize(
    ("field", "value", "message"),
    (
        (
            "source_close_inclusive_ns",
            str(OPEN_NS + DURATION_NS - 1),
            "inclusive close",
        ),
        ("source_open_ns", str(OPEN_NS + 1), "align"),
        ("open", "0", "positive"),
        ("high", "100", "high"),
        ("low", "101.5", "low"),
        ("volume", "-0.1", "volume"),
    ),
)
def test_normalizer_rejects_boundary_and_ohlcv_inconsistency(
    field: str,
    value: str,
    message: str,
) -> None:
    normalization = _module("ntv4.validation.normalization")
    with pytest.raises(ValueError, match=message):
        normalization.normalize_bar_candidate(
            _candidate(**{field: value}),
            settled_through_ns=str(OPEN_NS + DURATION_NS),
        )


def test_normalizer_rejects_forming_bars_and_nonmonotonic_artifact_rows() -> None:
    normalization = _module("ntv4.validation.normalization")
    with pytest.raises(ValueError, match="forming|settled"):
        normalization.normalize_bar_candidate(
            _candidate(),
            settled_through_ns=str(OPEN_NS + DURATION_NS - 1),
        )

    first = _candidate(source_row_number=1)
    earlier = _candidate(
        source_open_ns=str(OPEN_NS - DURATION_NS),
        source_close_inclusive_ns=str(OPEN_NS - 1_000_000),
        source_row_number=2,
    )
    with pytest.raises(ValueError, match="monotonic|order"):
        normalization.normalize_artifact_candidates(
            (first, earlier),
            settled_through_ns=str(OPEN_NS + DURATION_NS),
        )


def test_candidate_and_result_are_frozen_exact_types() -> None:
    normalization = _module("ntv4.validation.normalization")
    candidate = _candidate()
    with pytest.raises((TypeError, ValueError), match="source_row_number"):
        replace(candidate, source_row_number=True)
    with pytest.raises(TypeError, match="ProviderBarCandidate"):
        normalization.normalize_bar_candidate(
            {"candidate": "duck"},  # type: ignore[arg-type]
            settled_through_ns=str(OPEN_NS + DURATION_NS),
        )
