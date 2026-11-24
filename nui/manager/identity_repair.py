"""Least-privilege manager transport for reconciliation identity repair.

This module is intentionally independent of the manager's general PostgreSQL
pool.  Every operation opens one short-lived connection using only the
identity-repair manager secret and calls a database-owned function.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

try:
    import psycopg2
except ImportError:  # pragma: no cover - exercised through unavailable behavior
    psycopg2 = None


_DEFAULT_DSN_FILE = "/run/secrets/identity_repair_manager_dsn"
_APPLICATION_NAME = "ntv3-identity-repair-manager"


class IdentityRepairManagerError(RuntimeError):
    """Base class for stable manager-facing identity-repair failures."""


class IdentityRepairUnavailable(IdentityRepairManagerError):
    """The isolated capability is not configured or cannot be reached."""


class IdentityRepairNotFound(IdentityRepairManagerError):
    """The requested candidate does not exist."""


class IdentityRepairConflict(IdentityRepairManagerError):
    """The candidate changed or is not currently command-eligible."""


def _positive_exact_int(value: object, name: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{name} must be an exact positive integer")
    return value


@dataclass(frozen=True)
class CreateIdentityRepairCommandRequest:
    repair_id: int
    expected_candidate_version: int

    def __post_init__(self) -> None:
        _positive_exact_int(self.repair_id, "repair_id")
        _positive_exact_int(self.expected_candidate_version, "expected_candidate_version")


def _load_identity_repair_manager_dsn() -> str:
    configured = os.environ.get("IDENTITY_REPAIR_MANAGER_DSN_FILE", "").strip()
    path = Path(configured or _DEFAULT_DSN_FILE)
    try:
        return path.read_text(encoding="utf-8").strip()
    except (FileNotFoundError, PermissionError, OSError):
        return ""


def _default_connector(dsn: str, **kwargs):
    if psycopg2 is None:
        raise IdentityRepairUnavailable("identity-repair database driver is unavailable")
    return psycopg2.connect(dsn, **kwargs)


def _database_error(exc: Exception) -> IdentityRepairManagerError:
    code = getattr(exc, "pgcode", None) or getattr(exc, "sqlstate", None)
    if code == "P0002":
        return IdentityRepairNotFound("identity-repair candidate was not found")
    if code in {"40001", "55000", "23505"}:
        return IdentityRepairConflict("identity-repair candidate changed or is ineligible")
    if code in {"42501", "42883"}:
        return IdentityRepairUnavailable("identity-repair capability is not installed or permitted")
    return IdentityRepairUnavailable("identity-repair database operation is unavailable")


def _json_object(value: object) -> dict[str, Any]:
    if type(value) is str:
        try:
            value = json.loads(value)
        except Exception as exc:
            raise IdentityRepairUnavailable("identity-repair read model is malformed") from exc
    if type(value) is not dict:
        raise IdentityRepairUnavailable("identity-repair read model is malformed")
    return value


def _validate_repair_row(value: object) -> dict[str, Any]:
    if type(value) is not dict:
        raise IdentityRepairUnavailable("identity-repair read model is malformed")
    try:
        _positive_exact_int(value.get("repair_id"), "repair_id")
        _positive_exact_int(value.get("candidate_version"), "candidate_version")
    except (TypeError, ValueError) as exc:
        raise IdentityRepairUnavailable("identity-repair read model is malformed") from exc
    if type(value.get("command_eligible")) is not bool:
        raise IdentityRepairUnavailable("identity-repair read model is malformed")
    return value


_REQUIRED_IMMUTABLE_SCOPE = (
    "manager_strategy_id",
    "nt_strategy_id",
    "venue",
    "account_id",
    "position_mode",
    "journal_position_mode_source",
    "readiness_client_id",
    "instrument_id",
    "journal_cache_position_id",
    "cache_position_id",
    "reported_position_id",
    "opening_client_order_id",
    "direction",
)


def _validate_detail_scope(repair: dict[str, Any]) -> None:
    for key in _REQUIRED_IMMUTABLE_SCOPE:
        value = repair.get(key)
        if type(value) is not str or not value or value.strip() != value:
            raise IdentityRepairUnavailable("identity-repair read model is malformed")
    if repair["journal_position_mode_source"] != "runner_config":
        raise IdentityRepairUnavailable("identity-repair read model is malformed")
    if repair["position_mode"] not in {"HEDGING", "NETTING"}:
        raise IdentityRepairUnavailable("identity-repair read model is malformed")
    if repair["direction"] not in {"LONG", "SHORT"}:
        raise IdentityRepairUnavailable("identity-repair read model is malformed")
    if repair["cache_position_id"] != repair["reported_position_id"]:
        raise IdentityRepairUnavailable("identity-repair read model is malformed")
    if repair["journal_cache_position_id"] == repair["cache_position_id"]:
        raise IdentityRepairUnavailable("identity-repair read model is malformed")


def _validate_read_model(
    value: object,
    *,
    detail: bool,
    expected_repair_id: int | None = None,
) -> dict[str, Any]:
    data = _json_object(value)
    if type(data.get("contract_version")) is not int or data["contract_version"] != 1:
        raise IdentityRepairUnavailable("identity-repair read-model version is unsupported")
    if type(data.get("auto_enqueue_enabled")) is not bool:
        raise IdentityRepairUnavailable("identity-repair read model is malformed")
    if detail:
        if data.get("repair") is None:
            raise IdentityRepairNotFound("identity-repair candidate was not found")
        if type(data.get("repair")) is not dict:
            raise IdentityRepairUnavailable("identity-repair read model is malformed")
        _validate_repair_row(data["repair"])
        if data["repair"]["repair_id"] != expected_repair_id:
            raise IdentityRepairUnavailable("identity-repair read model is malformed")
        _validate_detail_scope(data["repair"])
        for key in ("observations", "audit"):
            if type(data.get(key)) is not list:
                raise IdentityRepairUnavailable("identity-repair read model is malformed")
    else:
        if type(data.get("total")) is not int or data["total"] < 0:
            raise IdentityRepairUnavailable("identity-repair read model is malformed")
        if type(data.get("repairs")) is not list:
            raise IdentityRepairUnavailable("identity-repair read model is malformed")
        for repair in data["repairs"]:
            _validate_repair_row(repair)
    return data


class IdentityRepairManagerTransport:
    """Fresh bounded connection boundary for manager read and intent calls."""

    def __init__(
        self,
        *,
        dsn_loader: Callable[[], str] = _load_identity_repair_manager_dsn,
        connector: Callable[..., Any] = _default_connector,
    ) -> None:
        self._dsn_loader = dsn_loader
        self._connector = connector

    def _connect(self):
        dsn = self._dsn_loader()
        if type(dsn) is not str or not dsn.strip():
            raise IdentityRepairUnavailable("identity-repair manager secret is not configured")
        try:
            conn = self._connector(
                dsn,
                connect_timeout=2,
                application_name=_APPLICATION_NAME,
            )
        except IdentityRepairManagerError:
            raise
        except Exception as exc:
            raise _database_error(exc) from exc
        if getattr(conn, "autocommit", None) is not False:
            try:
                conn.close()
            except Exception:
                pass
            raise IdentityRepairUnavailable("identity-repair connection is not transactional")
        return conn

    @staticmethod
    def _prepare(cursor) -> None:
        cursor.execute("SET LOCAL statement_timeout = '3s'; SET LOCAL lock_timeout = '1s'")

    def _read(self, *, repair_id: int | None, limit: int, offset: int) -> dict[str, Any]:
        if repair_id is not None:
            _positive_exact_int(repair_id, "repair_id")
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be an exact integer between 1 and 200")
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be an exact non-negative integer")
        conn = self._connect()
        try:
            with conn.cursor() as cursor:
                self._prepare(cursor)
                cursor.execute(
                    "SELECT public.read_reconciliation_identity_repair_model(%s, %s, %s)",
                    (repair_id, limit, offset),
                )
                row = cursor.fetchone()
            if type(row) not in {tuple, list} or len(row) != 1:
                raise IdentityRepairUnavailable("identity-repair read model is malformed")
            return _validate_read_model(
                row[0],
                detail=repair_id is not None,
                expected_repair_id=repair_id,
            )
        except IdentityRepairManagerError:
            raise
        except Exception as exc:
            raise _database_error(exc) from exc
        finally:
            try:
                conn.rollback()
            finally:
                conn.close()

    def list_repairs(self, *, limit: int, offset: int) -> dict[str, Any]:
        return self._read(repair_id=None, limit=limit, offset=offset)

    def get_repair(self, *, repair_id: int) -> dict[str, Any]:
        return self._read(repair_id=repair_id, limit=1, offset=0)

    def create_command(
        self,
        request: CreateIdentityRepairCommandRequest,
        *,
        actor: str,
    ) -> dict[str, Any]:
        if type(request) is not CreateIdentityRepairCommandRequest:
            raise TypeError("request must be an exact CreateIdentityRepairCommandRequest")
        if type(actor) is not str or not actor.strip() or len(actor.encode("utf-8")) > 128:
            raise ValueError("actor must be a non-empty authenticated principal")
        conn = self._connect()
        committed = False
        try:
            with conn.cursor() as cursor:
                self._prepare(cursor)
                cursor.execute(
                    "SELECT public.create_reconciliation_identity_repair_command(%s, %s, %s)",
                    (
                        request.repair_id,
                        request.expected_candidate_version,
                        actor,
                    ),
                )
                row = cursor.fetchone()
            if type(row) not in {tuple, list} or len(row) != 1:
                raise IdentityRepairUnavailable("identity-repair command result is malformed")
            command_id = row[0]
            _positive_exact_int(command_id, "command_id")
            result = {
                "command_id": command_id,
                "repair_id": request.repair_id,
                "candidate_version": request.expected_candidate_version,
                "status": "queued",
            }
            conn.commit()
            committed = True
            return result
        except IdentityRepairManagerError:
            raise
        except (TypeError, ValueError):
            raise
        except Exception as exc:
            raise _database_error(exc) from exc
        finally:
            if not committed:
                try:
                    conn.rollback()
                except Exception:
                    pass
            conn.close()
