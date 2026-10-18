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


def _native_envelope(
    request: PositionReadinessRequest,
    reports: tuple[PositionStatusReport, ...],
) -> PositionReadinessEnvelope:
    return PositionReadinessEnvelope(
        request=request,
        outcome=PositionReadinessOutcome.COMPLETE,
        health=PositionReadinessHealth.HEALTHY,
        position_mode="HEDGING",
        mode_source_timestamp_ns=100,
        mode_source_generation=request.generation,
        completed_at_ns=101,
        raw_reports=reports,
        report_provenance=(PositionReportProvenance.NATIVE,) * len(reports),
    )


class _RequestIdSubclass(str):
    pass


class _SpoofedQuantity:
    def as_decimal(self):
        return 1


class _ExplodingQuantity:
    def as_decimal(self):
        raise RuntimeError("broken quantity accessor")


class _ExplodingString(str):
    def strip(self):
        raise RuntimeError("broken mode accessor")


class _ExplodingReports:
    def __bool__(self):
        raise RuntimeError("broken report container")


class _ExplodingProvenance:
    def __iter__(self):
        raise RuntimeError("broken provenance container")


@pytest.mark.parametrize("request_id", [[], 123, _RequestIdSubclass("request-1")])
def test_position_readiness_request_rejects_non_exact_string_request_id(request_id) -> None:
    with pytest.raises(ValueError, match="request_id"):
        PositionReadinessRequest(
            client_id=ClientId("BINANCE-001"),
            account_id=AccountId("BINANCE-001"),
            instrument_id=TestIdStubs.audusd_id(),
            request_id=request_id,
            generation=7,
        )


@pytest.mark.parametrize("generation", [True, 1.5])
def test_position_readiness_request_rejects_non_integer_generation(generation) -> None:
    with pytest.raises(ValueError, match="generation"):
        PositionReadinessRequest(
            client_id=ClientId("BINANCE-001"),
            account_id=AccountId("BINANCE-001"),
            instrument_id=TestIdStubs.audusd_id(),
            request_id="request-1",
            generation=generation,
        )


def test_position_readiness_request_rejects_boolean_contract_version() -> None:
    with pytest.raises(ValueError, match="contract version"):
        PositionReadinessRequest(
            client_id=ClientId("BINANCE-001"),
            account_id=AccountId("BINANCE-001"),
            instrument_id=TestIdStubs.audusd_id(),
            request_id="request-1",
            generation=7,
            contract_version=True,
        )


def test_position_readiness_envelope_rejects_boolean_contract_version() -> None:
    with pytest.raises(ValueError, match="contract version"):
        PositionReadinessEnvelope(
            request=_readiness_request(),
            outcome=PositionReadinessOutcome.COMPLETE_EMPTY,
            health=PositionReadinessHealth.HEALTHY,
            position_mode="HEDGING",
            mode_source_timestamp_ns=100,
            mode_source_generation=7,
            completed_at_ns=101,
            contract_version=True,
        )


def test_position_readiness_command_deserialization_rejects_boolean_contract_version() -> None:
    values = {
        "type": "GeneratePositionReadiness",
        "contract_version": True,
        "client_id": "BINANCE-001",
        "account_id": "BINANCE-001",
        "instrument_id": TestIdStubs.audusd_id().value,
        "request_id": "request-1",
        "command_id": str(UUID4()),
        "ts_init": 100,
        "correlation_id": None,
    }

    with pytest.raises(ValueError, match="contract version"):
        GeneratePositionReadiness.from_dict(values)


@pytest.mark.parametrize(
    ("side", "quantity", "venue_position_id"),
    [
        (PositionSide.LONG, Quantity.zero(), PositionId("venue-position-id")),
        (PositionSide.SHORT, Quantity.zero(), PositionId("venue-position-id")),
        (PositionSide.NO_POSITION_SIDE, Quantity.from_int(1), PositionId("venue-position-id")),
        (PositionSide.LONG, Quantity.from_int(1), None),
    ],
)
def test_native_identity_proof_rejects_non_identity_reports(
    side,
    quantity,
    venue_position_id,
) -> None:
    request = _readiness_request()
    report = PositionStatusReport(
        account_id=request.account_id,
        instrument_id=request.instrument_id,
        venue_position_id=venue_position_id,
        position_side=side,
        quantity=quantity,
        report_id=UUID4(),
        ts_last=100,
        ts_init=100,
    )

    assert not _native_envelope(request, (report,)).is_native_identity_proof


def test_native_identity_proof_rejects_duplicate_reported_position_ids() -> None:
    request = _readiness_request()
    first = _native_open_report(request)
    second = PositionStatusReport(
        account_id=request.account_id,
        instrument_id=request.instrument_id,
        venue_position_id=first.venue_position_id,
        position_side=PositionSide.SHORT,
        quantity=Quantity.from_int(1),
        report_id=UUID4(),
        ts_last=100,
        ts_init=100,
    )

    assert not _native_envelope(request, (first, second)).is_native_identity_proof


def test_native_identity_proof_defensively_rechecks_report_scope() -> None:
    request = _readiness_request()
    report = _native_open_report(request)
    envelope = _native_envelope(request, (report,))
    report.account_id = AccountId("BINANCE-OTHER")

    assert not envelope.is_native_identity_proof


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("account_id", "BINANCE-001"),
        ("instrument_id", "AUD/USD.SIM"),
        ("position_side", "LONG"),
        ("quantity", _SpoofedQuantity()),
        ("venue_position_id", "venue-position-id"),
    ],
)
def test_native_identity_proof_rejects_spoofed_report_identity_types(field, value) -> None:
    request = _readiness_request()
    report = _native_open_report(request)
    envelope = _native_envelope(request, (report,))
    setattr(report, field, value)

    assert not envelope.is_native_identity_proof


def test_native_identity_proof_is_total_for_exploding_report_accessor() -> None:
    request = _readiness_request()
    report = _native_open_report(request)
    envelope = _native_envelope(request, (report,))
    report.quantity = _ExplodingQuantity()

    assert not envelope.is_native_identity_proof


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("position_mode", _ExplodingString("HEDGING")),
        ("raw_reports", _ExplodingReports()),
        ("report_provenance", _ExplodingProvenance()),
    ],
)
def test_native_identity_proof_is_total_for_exploding_envelope_fields(field, value) -> None:
    request = _readiness_request()
    envelope = _native_envelope(request, (_native_open_report(request),))
    object.__setattr__(envelope, field, value)

    assert not envelope.is_native_identity_proof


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
