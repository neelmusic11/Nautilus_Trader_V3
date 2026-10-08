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
