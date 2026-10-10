import pytest

from nautilus_trader.core.uuid import UUID4
from nautilus_trader.execution.messages import GeneratePositionReadiness
from nautilus_trader.execution.reports import PositionReadinessEnvelope
from nautilus_trader.execution.reports import PositionReadinessHealth
from nautilus_trader.execution.reports import PositionReadinessOutcome
from nautilus_trader.execution.reports import PositionReadinessRequest
from nautilus_trader.execution.reports import PositionReportProvenance
from nautilus_trader.execution.reports import PositionStatusReport
from nautilus_trader.model.enums import PositionSide
from nautilus_trader.model.identifiers import AccountId
from nautilus_trader.model.identifiers import ClientId
from nautilus_trader.model.identifiers import PositionId
from nautilus_trader.model.objects import Quantity
from nautilus_trader.test_kit.stubs.identifiers import TestIdStubs


def _readiness_request() -> PositionReadinessRequest:
    return PositionReadinessRequest(
        client_id=ClientId("BINANCE-001"),
        account_id=AccountId("BINANCE-001"),
        instrument_id=TestIdStubs.audusd_id(),
        request_id="request-1",
        generation=7,
    )


def _native_open_report(request: PositionReadinessRequest) -> PositionStatusReport:
    return PositionStatusReport(
        account_id=request.account_id,
        instrument_id=request.instrument_id,
        venue_position_id=PositionId("venue-position-id"),
        position_side=PositionSide.LONG,
        quantity=Quantity.from_int(1),
        report_id=UUID4(),
        ts_last=100,
        ts_init=100,
    )


def test_complete_empty_readiness_envelope_round_trips_without_flat_proof() -> None:
    request = PositionReadinessRequest(
        client_id=ClientId("BINANCE-001"),
        account_id=AccountId("BINANCE-001"),
        instrument_id=TestIdStubs.audusd_id(),
        request_id="request-1",
        generation=7,
    )
    envelope = PositionReadinessEnvelope.complete_empty(
        request=request,
        position_mode="HEDGING",
        mode_source_timestamp_ns=100,
        mode_source_generation=7,
        completed_at_ns=101,
    )

    restored = PositionReadinessEnvelope.from_dict(envelope.to_dict())

    assert restored.request == request
    assert restored.outcome is PositionReadinessOutcome.COMPLETE_EMPTY
    assert restored.health is PositionReadinessHealth.HEALTHY
    assert restored.raw_reports == ()
    assert not restored.is_native_identity_proof


def test_complete_readiness_envelope_rejects_an_empty_raw_report_set() -> None:
    request = PositionReadinessRequest(
        client_id=ClientId("BINANCE-001"),
        account_id=AccountId("BINANCE-001"),
        instrument_id=TestIdStubs.audusd_id(),
        request_id="request-1",
        generation=7,
    )

    with pytest.raises(ValueError, match="COMPLETE requires at least one raw report"):
        PositionReadinessEnvelope(
            request=request,
            outcome=PositionReadinessOutcome.COMPLETE,
            health=PositionReadinessHealth.HEALTHY,
            position_mode="HEDGING",
            mode_source_timestamp_ns=100,
            mode_source_generation=7,
            completed_at_ns=101,
        )


@pytest.mark.parametrize(
    ("overrides", "expected_error"),
    [
        ({"position_mode": ""}, "position mode"),
        ({"position_mode": "UNKNOWN"}, "position mode"),
        ({"mode_source_timestamp_ns": None}, "mode source timestamp"),
        ({"mode_source_timestamp_ns": -1}, "mode source timestamp"),
        ({"mode_source_timestamp_ns": 1.5}, "mode source timestamp"),
        ({"mode_source_timestamp_ns": True}, "mode source timestamp"),
        ({"completed_at_ns": -1}, "mode source timestamp"),
        ({"completed_at_ns": 1.5}, "mode source timestamp"),
        ({"completed_at_ns": True}, "mode source timestamp"),
        ({"mode_source_generation": None}, "mode source generation"),
        ({"mode_source_generation": 0}, "mode source generation"),
        ({"mode_source_generation": 1.5}, "mode source generation"),
        ({"mode_source_generation": True}, "mode source generation"),
        ({"mode_source_timestamp_ns": 102}, "mode source timestamp"),
    ],
)
def test_healthy_readiness_requires_verified_fresh_position_mode_metadata(
    overrides,
    expected_error,
) -> None:
    values = {
        "request": _readiness_request(),
        "outcome": PositionReadinessOutcome.COMPLETE_EMPTY,
        "health": PositionReadinessHealth.HEALTHY,
        "position_mode": "HEDGING",
        "mode_source_timestamp_ns": 100,
        "mode_source_generation": 7,
        "completed_at_ns": 101,
    }
    values.update(overrides)

    with pytest.raises(ValueError, match=expected_error):
        PositionReadinessEnvelope(**values)


@pytest.mark.parametrize(
    "health",
    [PositionReadinessHealth.DEGRADED, PositionReadinessHealth.UNSUPPORTED_MODE],
)
def test_non_healthy_terminal_readiness_allows_unknown_mode_metadata(health) -> None:
    envelope = PositionReadinessEnvelope(
        request=_readiness_request(),
        outcome=PositionReadinessOutcome.FAILED,
        health=health,
        position_mode="UNKNOWN",
        mode_source_timestamp_ns=None,
        mode_source_generation=None,
        completed_at_ns=101,
    )

    assert not envelope.is_native_identity_proof


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("mode_source_timestamp_ns", -1),
        ("mode_source_timestamp_ns", True),
        ("completed_at_ns", -1),
        ("completed_at_ns", 1.5),
        ("completed_at_ns", True),
        ("mode_source_generation", None),
        ("mode_source_generation", 1.5),
        ("mode_source_generation", True),
    ],
)
def test_native_identity_proof_defensively_requires_valid_mode_metadata(field, value) -> None:
    request = _readiness_request()
    report = _native_open_report(request)
    envelope = PositionReadinessEnvelope(
        request=request,
        outcome=PositionReadinessOutcome.COMPLETE,
        health=PositionReadinessHealth.HEALTHY,
        position_mode="HEDGING",
        mode_source_timestamp_ns=100,
        mode_source_generation=7,
        completed_at_ns=101,
        raw_reports=(report,),
        report_provenance=(PositionReportProvenance.NATIVE,),
    )
    object.__setattr__(envelope, field, value)

    assert not envelope.is_native_identity_proof


@pytest.mark.parametrize(
    "provenance",
    [
        PositionReportProvenance.NATIVE,
        PositionReportProvenance.DERIVED,
        PositionReportProvenance.SYNTHETIC,
    ],
)
def test_flat_or_non_native_report_with_venue_position_id_never_proves_identity(provenance) -> None:
    request = PositionReadinessRequest(
        client_id=ClientId("BINANCE-001"),
        account_id=AccountId("BINANCE-001"),
        instrument_id=TestIdStubs.audusd_id(),
        request_id="request-1",
        generation=7,
    )
    report = PositionStatusReport(
        account_id=request.account_id,
        instrument_id=request.instrument_id,
        venue_position_id=PositionId("venue-derived-id"),
        position_side=PositionSide.FLAT,
        quantity=Quantity.zero(),
        report_id=UUID4(),
        ts_last=100,
        ts_init=100,
    )
    envelope = PositionReadinessEnvelope(
        request=request,
        outcome=PositionReadinessOutcome.COMPLETE,
        health=PositionReadinessHealth.HEALTHY,
        position_mode="HEDGING",
        mode_source_timestamp_ns=100,
        mode_source_generation=7,
        completed_at_ns=101,
        raw_reports=(report,),
        report_provenance=(provenance,),
    )

    assert not envelope.is_native_identity_proof


def test_position_readiness_query_round_trips_core_owned_contract_version() -> None:
    command = GeneratePositionReadiness(
        client_id=ClientId("BINANCE-001"),
        account_id=AccountId("BINANCE-001"),
        instrument_id=TestIdStubs.audusd_id(),
        request_id="request-1",
        command_id=UUID4(),
        ts_init=100,
    )

    restored = GeneratePositionReadiness.from_dict(command.to_dict(command))

    assert restored.client_id == command.client_id
    assert restored.account_id == command.account_id
    assert restored.instrument_id == command.instrument_id
    assert restored.request_id == "request-1"
    assert command.contract_version == 1
    assert restored.contract_version == 1
    assert command.to_dict(command)["contract_version"] == 1
    assert "generation" not in command.to_dict(command)


def test_position_readiness_query_rejects_an_unsupported_contract_version() -> None:
    values = {
        "type": "GeneratePositionReadiness",
        "contract_version": 2,
        "client_id": "BINANCE-001",
        "account_id": "BINANCE-001",
        "instrument_id": TestIdStubs.audusd_id().value,
        "request_id": "request-1",
        "command_id": str(UUID4()),
        "ts_init": 100,
        "correlation_id": None,
    }

    with pytest.raises(ValueError, match="Unsupported position-readiness contract version"):
        GeneratePositionReadiness.from_dict(values)
