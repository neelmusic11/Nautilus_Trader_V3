"""Authenticated manager API for reconciliation identity-repair intent."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, conint

from nui.manager.auth import _SESSION_COOKIE, require_csrf_token, security
from nui.manager.identity_repair import CreateIdentityRepairCommandRequest
from nui.manager.identity_repair import IdentityRepairConflict
from nui.manager.identity_repair import IdentityRepairManagerTransport
from nui.manager.identity_repair import IdentityRepairNotFound
from nui.manager.identity_repair import IdentityRepairUnavailable


router = APIRouter(prefix="/api/v1/identity-repairs", tags=["identity-repairs"])
_transport = IdentityRepairManagerTransport()


class IdentityRepairCommandBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repair_id: conint(strict=True, gt=0)
    expected_candidate_version: conint(strict=True, gt=0)


def _require_authed_local(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    session_token: Optional[str] = Cookie(default=None, alias=_SESSION_COOKIE),
) -> dict:
    from nui.manager.manager import _require_authed as _impl

    return _impl(credentials=credentials, session_token=session_token)


def set_identity_repair_transport_for_tests(transport) -> None:
    """Replace the passive transport in focused tests; never opens a connection."""
    global _transport
    _transport = transport if transport is not None else IdentityRepairManagerTransport()


def _map_failure(exc: Exception) -> HTTPException:
    if isinstance(exc, IdentityRepairNotFound):
        return HTTPException(404, "Identity-repair candidate not found")
    if isinstance(exc, IdentityRepairConflict):
        return HTTPException(
            409,
            "Candidate changed or is no longer eligible; refresh and review again",
        )
    if isinstance(exc, IdentityRepairUnavailable):
        return HTTPException(503, "Identity-repair capability is unavailable")
    return HTTPException(500, "Identity-repair request failed")


@router.get("")
def list_identity_repairs(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _auth: dict = Depends(_require_authed_local),
):
    try:
        return _transport.list_repairs(limit=limit, offset=offset)
    except Exception as exc:
        raise _map_failure(exc) from exc


@router.get("/{repair_id}")
def get_identity_repair(
    repair_id: int,
    _auth: dict = Depends(_require_authed_local),
):
    if type(repair_id) is not int or repair_id <= 0:
        raise HTTPException(422, "repair_id must be a positive integer")
    try:
        return _transport.get_repair(repair_id=repair_id)
    except Exception as exc:
        raise _map_failure(exc) from exc


@router.post("/commands")
def create_identity_repair_command(
    body: IdentityRepairCommandBody,
    _auth: dict = Depends(_require_authed_local),
    _csrf: None = Depends(require_csrf_token),
):
    principal = _auth.get("sub") if type(_auth) is dict else None
    if type(principal) is not str or not principal.strip():
        raise HTTPException(401, "Authenticated principal is unavailable")
    request = CreateIdentityRepairCommandRequest(
        repair_id=body.repair_id,
        expected_candidate_version=body.expected_candidate_version,
    )
    try:
        return _transport.create_command(request, actor=principal)
    except Exception as exc:
        raise _map_failure(exc) from exc
