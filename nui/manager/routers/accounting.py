"""Authenticated accounting reset preview, execute, and pool reconciliation API."""
from __future__ import annotations

from typing import Annotated, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from nui.manager import recovery_ops
from nui.manager.accounting_admin import (
    AccountingAdminService, AccountingConflict, AccountingNotFound,
    AccountingUnavailable, ResetExecution, _default_service,
)
from nui.manager.auth import _SESSION_COOKIE, require_csrf_token, security
from nui.sdk.risk_calendar import validate_iana_timezone


router = APIRouter(prefix="/api/v1/accounting", tags=["accounting"])
_service: AccountingAdminService = _default_service

TrimmedReason = Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=256, pattern=r"^\S(?:.*\S)?$")]
Token = Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=256, pattern=r"^\S+$")]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
UUIDText = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")]
DecimalText = Annotated[str, StringConstraints(min_length=1, max_length=80, pattern=r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$")]
BoundedText = Annotated[str, StringConstraints(min_length=1, max_length=256)]
Asset = Annotated[str, StringConstraints(min_length=1, max_length=32, pattern=r"^[A-Z0-9]+$")]
VenueAsset = Annotated[
    str, StringConstraints(min_length=1, max_length=32, pattern=r"^\S+$"),
]
StrategyId = Annotated[
    str,
    StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$"),
]
FixedCapital = Annotated[
    str, StringConstraints(pattern=r"^(?:0|[1-9][0-9]*)\.[0-9]{3}$")
]


class StrictResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class MoneyEvidence(StrictResponse):
    asset: Asset
    amount: DecimalText


class InventoryEvidence(StrictResponse):
    asset: VenueAsset
    amount: DecimalText


class SignedBalanceEvidence(StrictResponse):
    asset: VenueAsset
    free: DecimalText
    locked: DecimalText
    total: DecimalText


class CostBasisEvidence(StrictResponse):
    status: Literal["KNOWN", "UNKNOWN"]
    amount: Optional[DecimalText]
    source: Literal["SIGNED_CASH", "SIGNED_QUANTITY_ONLY", "ALLOCATION_TRUNCATION"]


class OpeningHouseEvidence(StrictResponse):
    account_key: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    asset: VenueAsset
    amount: DecimalText
    cost_basis: CostBasisEvidence


class ResetPreconditions(StrictResponse):
    fresh: bool
    flat: bool
    orderless: bool


class SymbolMarketEvidence(StrictResponse):
    symbol: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    base_asset: VenueAsset
    quote_asset: VenueAsset
    status: Annotated[str, StringConstraints(min_length=1, max_length=32)]


class SymbolUniverseEvidence(StrictResponse):
    complete: Literal[True]
    endpoint: Literal["/api/v3/exchangeInfo"]
    markets: Annotated[list[SymbolMarketEvidence], Field(min_length=1, max_length=5000)]
    provenance_hash: Digest
    coverage_required_through: Annotated[
        str, StringConstraints(min_length=20, max_length=64)
    ]
    coverage_symbols: Annotated[
        list[Annotated[str, StringConstraints(pattern=r"^[A-Z0-9]+$", max_length=64)]],
        Field(min_length=1, max_length=5000),
    ]
    coverage_status: Literal["VERIFIED", "DEMO_OPERATOR_RESET_EXCEPTION"]


class CapitalTarget(StrictResponse):
    strategy_id: StrategyId
    target_realized_wallet: FixedCapital


class ResetPreviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reason: TrimmedReason
    targets: Annotated[list[CapitalTarget], Field(min_length=1, max_length=256)]


class ResetBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    preview_id: UUIDText
    preview_token: Token
    payload_hash: Digest
    source_hash: Digest
    reason: TrimmedReason
    targets: Annotated[list[CapitalTarget], Field(min_length=1, max_length=256)]


class CapitalAdjustmentPreviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reason: TrimmedReason
    targets: Annotated[list[CapitalTarget], Field(min_length=1, max_length=256)]


class CapitalAdjustmentExecuteBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    preview_id: UUIDText
    preview_token: Token
    reason: TrimmedReason
    targets: Annotated[list[CapitalTarget], Field(min_length=1, max_length=256)]


class ResetPreviewResponse(StrictResponse):
    preview_id: UUIDText
    preview_token: Token
    pool_id: UUIDText
    mode: BoundedText
    baseline: MoneyEvidence
    inventory: Annotated[list[InventoryEvidence], Field(max_length=1000)]
    signed_balances: Annotated[list[SignedBalanceEvidence], Field(max_length=1000)]
    symbol_universe: Optional[SymbolUniverseEvidence]
    opening_house: Annotated[list[OpeningHouseEvidence], Field(min_length=1, max_length=1001)]
    preconditions: ResetPreconditions
    reason: TrimmedReason
    source_hash: Digest
    payload_hash: Digest
    expires_at: Annotated[str, StringConstraints(min_length=20, max_length=64)]
    credential_fingerprint: Digest
    account_uid: Annotated[int, Field(strict=True, gt=0)]
    binance_environment: BoundedText
    risk_timezone: BoundedText
    capital_version: Literal[1]
    capital_hash: Digest
    targets: Annotated[list[CapitalTarget], Field(min_length=1, max_length=256)]


class RiskTimezoneBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    risk_timezone: Annotated[str, StringConstraints(min_length=1, max_length=128)]

    @field_validator("risk_timezone")
    @classmethod
    def _iana_name(cls, value: str) -> str:
        return validate_iana_timezone(value)


class RiskTimezoneResponse(StrictResponse):
    risk_timezone: BoundedText
    previous_risk_timezone: Optional[BoundedText]
    changed: bool
    warning: Optional[BoundedText]


class ResetExecutionResponse(StrictResponse):
    preview_id: UUIDText
    epoch_id: UUIDText
    reconciliation_id: UUIDText
    state: Literal["ACTIVE"]
    entry_authorization_enabled: Literal[False]
    allocation_basis: Literal["FIXED_AMOUNT"]
    capital_version: Literal[1]
    capital_hash: Digest


class ReconciliationResponse(StrictResponse):
    pool_id: UUIDText
    epoch_id: Optional[UUIDText]
    epoch_state: Optional[Annotated[str, StringConstraints(max_length=32)]]
    status: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    entry_authorization_enabled: bool
    expected_amount: Optional[DecimalText]
    observed_amount: Optional[DecimalText]
    difference: Optional[DecimalText]
    source_fresh_at: Optional[Annotated[str, StringConstraints(min_length=20, max_length=64)]]
    evidence_watermark: Optional[Annotated[str, StringConstraints(max_length=256)]]


class CapitalAdjustmentEconomics(StrictResponse):
    strategy_id: StrategyId
    opening_allocation: DecimalText
    net_transfers: DecimalText
    net_contributed_capital: DecimalText
    trading_contribution: DecimalText
    current_realized_wallet: DecimalText
    requested_target: DecimalText
    computed_delta: DecimalText
    strategy_free_capital: Optional[DecimalText]
    resulting_house: DecimalText
    free_capital_check: bool


class CapitalAdjustmentResponse(StrictResponse):
    preview_id: UUIDText
    preview_token: Optional[Token] = None
    pool_id: Optional[UUIDText] = None
    epoch_id: Optional[UUIDText] = None
    capital_version: Optional[Annotated[int, Field(strict=True, ge=1)]] = None
    capital_hash: Optional[Digest] = None
    expected_version: Optional[Annotated[int, Field(strict=True, ge=0)]] = None
    expected_hash: Optional[Digest] = None
    next_version: Optional[Annotated[int, Field(strict=True, ge=1)]] = None
    targets: Optional[Annotated[list[CapitalTarget], Field(min_length=1, max_length=256)]] = None
    reason: Optional[TrimmedReason] = None
    expires_at: Optional[Annotated[str, StringConstraints(min_length=20, max_length=64)]] = None
    operator_identity: Optional[BoundedText] = None
    economics: Optional[
        Annotated[list[CapitalAdjustmentEconomics], Field(min_length=1, max_length=256)]
    ] = None
    journal_event_id: Optional[UUIDText] = None
    replayed: Optional[bool] = None


class ReservationRecoveryBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    reason: TrimmedReason


class ReservationRecoveryResponse(StrictResponse):
    pool_id: UUIDText
    reservation_id: UUIDText
    state: Literal["RELEASED"]
    replayed: bool


def _require_authed_local(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    from nui.manager.manager import _require_authed as _impl
    return _impl(credentials=credentials, session_token=session_token)


def set_accounting_service_for_tests(service) -> None:
    global _service
    _service = service if service is not None else _default_service


def _actor(auth: dict) -> str:
    recovery_ops.require_recovery_admin(auth)
    principal = auth.get("sub") if type(auth) is dict else None
    if type(principal) is not str or not principal.strip():
        raise HTTPException(401, "Authenticated principal is unavailable")
    return principal


def _map_failure(exc: Exception) -> HTTPException:
    if isinstance(exc, AccountingNotFound):
        return HTTPException(404, "Accounting pool or reset preview not found")
    if isinstance(exc, AccountingConflict):
        return HTTPException(409, str(exc))
    if isinstance(exc, AccountingUnavailable):
        return HTTPException(503, "Accounting admin capability or signed venue evidence is unavailable")
    if isinstance(exc, (TypeError, ValueError)):
        return HTTPException(422, str(exc))
    return HTTPException(500, "Accounting admin request failed")


@router.put("/risk-timezone", response_model=RiskTimezoneResponse)
def set_risk_timezone(
    body: RiskTimezoneBody,
    _auth: dict = Depends(_require_authed_local),
    _csrf: None = Depends(require_csrf_token),
):
    try:
        return RiskTimezoneResponse.model_validate(
            _service.configure_risk_timezone(
                risk_timezone=body.risk_timezone, actor=_actor(_auth),
            )
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _map_failure(exc) from exc


@router.post("/pools/{pool_id}/reset/preview", response_model=ResetPreviewResponse)
def preview_reset(
    pool_id: UUID,
    body: ResetPreviewBody,
    _auth: dict = Depends(_require_authed_local),
    _csrf: None = Depends(require_csrf_token),
):
    try:
        return _service.preview_reset(
            pool_id=str(pool_id), actor=_actor(_auth), reason=body.reason,
            targets=[row.model_dump() for row in body.targets],
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _map_failure(exc) from exc


@router.post("/pools/{pool_id}/reset", response_model=ResetExecutionResponse)
def execute_reset(
    pool_id: UUID,
    body: ResetBody,
    _auth: dict = Depends(_require_authed_local),
    _csrf: None = Depends(require_csrf_token),
):
    try:
        return _service.execute_reset(
            pool_id=str(pool_id), actor=_actor(_auth),
            request=ResetExecution(
                preview_id=UUID(body.preview_id), preview_token=body.preview_token,
                payload_hash=body.payload_hash, source_hash=body.source_hash,
                reason=body.reason,
                targets=tuple(
                    (row.strategy_id, row.target_realized_wallet)
                    for row in body.targets
                ),
            ),
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _map_failure(exc) from exc


@router.get("/pools/{pool_id}/reconciliation", response_model=ReconciliationResponse)
def pool_reconciliation(
    pool_id: UUID,
    _auth: dict = Depends(_require_authed_local),
):
    try:
        return _service.get_reconciliation(pool_id=str(pool_id))
    except Exception as exc:
        raise _map_failure(exc) from exc


@router.post(
    "/pools/{pool_id}/capital-adjustments/preview",
    response_model=CapitalAdjustmentResponse,
)
def preview_capital_adjustment(
    pool_id: UUID,
    body: CapitalAdjustmentPreviewBody,
    _auth: dict = Depends(_require_authed_local),
    _csrf: None = Depends(require_csrf_token),
):
    try:
        return _service.preview_capital_adjustment(
            pool_id=str(pool_id), actor=_actor(_auth), reason=body.reason,
            targets=[row.model_dump() for row in body.targets],
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _map_failure(exc) from exc


@router.post(
    "/pools/{pool_id}/capital-adjustments/execute",
    response_model=CapitalAdjustmentResponse,
)
def execute_capital_adjustment(
    pool_id: UUID,
    body: CapitalAdjustmentExecuteBody,
    _auth: dict = Depends(_require_authed_local),
    _csrf: None = Depends(require_csrf_token),
):
    try:
        return _service.execute_capital_adjustment(
            pool_id=str(pool_id), actor=_actor(_auth), reason=body.reason,
            preview_id=UUID(body.preview_id), preview_token=body.preview_token,
            targets=[row.model_dump() for row in body.targets],
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _map_failure(exc) from exc


@router.post(
    "/pools/{pool_id}/reservations/{reservation_id}/recover",
    response_model=ReservationRecoveryResponse,
)
def recover_orphaned_reservation(
    pool_id: UUID,
    reservation_id: UUID,
    body: ReservationRecoveryBody,
    _auth: dict = Depends(_require_authed_local),
    _csrf: None = Depends(require_csrf_token),
):
    try:
        return _service.recover_orphaned_reservation(
            pool_id=str(pool_id), reservation_id=reservation_id,
            actor=_actor(_auth), reason=body.reason,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise _map_failure(exc) from exc
