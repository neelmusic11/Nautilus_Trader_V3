"""Fail-closed client for the database-owned identity-repair CAS.

This module never constructs journal ``UPDATE`` SQL. It can invoke only the
versioned database function installed by migration 58. The function owns all
candidate/command/journal locks, exact-scope checks, the one-column identity
compare-and-swap, immutable audit insertion, and lifecycle transition.

Nothing imports or calls this module automatically. Automatic enqueue remains
disabled, and callers must supply a freshly validated readiness receipt.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from decimal import InvalidOperation
import json
import math
import time
from typing import Any


_RECEIPT_KEYS = (
    "request_id",
    "client_id",
    "account_id",
    "instrument_id",
    "position_mode",
    "outcome",
    "health",
    "provenance",
    "reported_position_id",
    "position_side",
    "quantity",
    "reported_entry_price",
    "request_generation",
    "mode_source_generation",
    "mode_source_timestamp_ns",
    "report_observed_at_ns",
    "completed_at_ns",
    "received_at_ns",
    "requested_at_ns",
    "deadline_ns",
    "freshness_ns",
    "evidence_snapshot_hash",
)


def _require_positive_int(name: str, value: object) -> int:
    if type(value) is not int or value <= 0:
        raise TypeError(f"{name} must be a positive non-Boolean int")
    return value


def _require_nonnegative_int(name: str, value: object) -> int:
    if type(value) is not int or value < 0:
        raise TypeError(f"{name} must be a nonnegative non-Boolean int")
    return value


def _require_text(name: str, value: object) -> str:
    if type(value) is not str or not value.strip():
        raise TypeError(f"{name} must be a non-empty built-in str")
    return value


_MAX_CLAIM_LEASE_SECONDS = 300.0
_MAX_CLAIM_LEASE_ID_LENGTH = 256


@dataclass(frozen=True)
class ClaimIdentityRepairCommandRequest:
    """Exact, versioned input for the executor-only command claim function."""

    command_id: int
    lease_id: str
    lease_seconds: float | int
    contract_version: int = 1

    def __post_init__(self) -> None:
        if type(self.contract_version) is not int or self.contract_version != 1:
            raise ValueError("claim contract_version must be the built-in int 1")
        _require_positive_int("command_id", self.command_id)
        _require_text("lease_id", self.lease_id)
        if len(self.lease_id) > _MAX_CLAIM_LEASE_ID_LENGTH:
            raise ValueError("lease_id exceeds the claim API bound")
        if type(self.lease_seconds) not in (int, float):
            raise TypeError("lease_seconds must be a built-in finite positive number")
        if not math.isfinite(self.lease_seconds) or not 0 < self.lease_seconds <= _MAX_CLAIM_LEASE_SECONDS:
            raise ValueError("lease_seconds is outside the claim API bound")


@dataclass(frozen=True)
class ClaimIdentityRepairCommandResult:
    command_id: int
    lease_id: str
    lease_expires_ts: float | int
    actor: str
    actor_principal: str
    repair_id: int
    candidate_version: int
    manager_strategy_id: str
    nt_strategy_id: str
    venue: str
    client_id: str
    account_id: str
    position_mode: str
    instrument_id: str
    cache_position_id: str
    opening_order_id: str

    def __post_init__(self) -> None:
        _require_positive_int("command_id", self.command_id)
        _require_text("lease_id", self.lease_id)
        if type(self.lease_expires_ts) not in (int, float) or not math.isfinite(
            self.lease_expires_ts,
        ):
            raise TypeError("lease_expires_ts must be a built-in finite number")
        _require_text("actor", self.actor)
        _require_text("actor_principal", self.actor_principal)
        _require_positive_int("repair_id", self.repair_id)
        _require_positive_int("candidate_version", self.candidate_version)
        for name in (
            "manager_strategy_id",
            "nt_strategy_id",
            "venue",
            "client_id",
            "account_id",
            "instrument_id",
            "cache_position_id",
            "opening_order_id",
        ):
            _require_text(name, getattr(self, name))
        _require_text("position_mode", self.position_mode)
        if self.position_mode not in {"HEDGING", "NETTING"}:
            raise ValueError("claim result position mode is not repair-eligible")


@dataclass(frozen=True)
class IdentityRepairApplyRequest:
    repair_id: int
    expected_candidate_version: int
    expected_evidence_snapshot_hash: str
    expected_candidate_fingerprint: str
    expected_journal_identity_revision: int
    expected_current_cache_position_id: str
    proposed_cache_position_id: str
    actor: str
    command_id: int
    command_lease_id: str
    readiness_receipt: dict[str, Any]

    def __post_init__(self) -> None:
        _require_positive_int("repair_id", self.repair_id)
        _require_positive_int(
            "expected_candidate_version",
            self.expected_candidate_version,
        )
        _require_text(
            "expected_evidence_snapshot_hash",
            self.expected_evidence_snapshot_hash,
        )
        _require_text(
            "expected_candidate_fingerprint",
            self.expected_candidate_fingerprint,
        )
        _require_positive_int(
            "expected_journal_identity_revision",
            self.expected_journal_identity_revision,
        )
        _require_text(
            "expected_current_cache_position_id",
            self.expected_current_cache_position_id,
        )
        _require_text(
            "proposed_cache_position_id",
            self.proposed_cache_position_id,
        )
        if self.proposed_cache_position_id == self.expected_current_cache_position_id:
            raise ValueError("proposed identity must differ from current identity")
        _require_text("actor", self.actor)
        _require_positive_int("command_id", self.command_id)
        _require_text("command_lease_id", self.command_lease_id)
        if type(self.readiness_receipt) is not dict:
            raise TypeError("readiness_receipt must be a built-in dict")
        if not all(key in self.readiness_receipt for key in _RECEIPT_KEYS):
            raise ValueError("readiness_receipt is incomplete")
        _require_text("readiness_receipt.request_id", self.readiness_receipt["request_id"])
        for key in ("client_id", "account_id", "instrument_id"):
            _require_text(
                f"readiness_receipt.{key}",
                self.readiness_receipt[key],
            )
        position_mode = _require_text(
            "readiness_receipt.position_mode",
            self.readiness_receipt["position_mode"],
        )
        if position_mode not in {"HEDGING", "NETTING"}:
            raise ValueError("readiness receipt position mode is not repair-eligible")
        if self.readiness_receipt["outcome"] != "COMPLETE":
            raise ValueError("readiness receipt outcome is not complete")
        if self.readiness_receipt["health"] != "HEALTHY":
            raise ValueError("readiness receipt health is not healthy")
        provenance = self.readiness_receipt["provenance"]
        if (
            type(provenance) is not list
            or not provenance
            or any(type(value) is not str or value != "NATIVE" for value in provenance)
        ):
            raise ValueError("readiness receipt provenance is not raw-native")
        reported_position_id = _require_text(
            "readiness_receipt.reported_position_id",
            self.readiness_receipt["reported_position_id"],
        )
        if reported_position_id != self.proposed_cache_position_id:
            raise ValueError("readiness receipt reported identity does not match proposal")
        position_side = _require_text(
            "readiness_receipt.position_side",
            self.readiness_receipt["position_side"],
        )
        if position_side not in {"LONG", "SHORT"}:
            raise ValueError("readiness receipt side is not non-flat")
        quantity = _require_text(
            "readiness_receipt.quantity",
            self.readiness_receipt["quantity"],
        )
        try:
            parsed_quantity = Decimal(quantity)
        except InvalidOperation as exc:
            raise ValueError("readiness receipt quantity is invalid") from exc
        if not parsed_quantity.is_finite() or parsed_quantity <= 0:
            raise ValueError("readiness receipt quantity must be finite and positive")
        reported_entry_price = _require_text(
            "readiness_receipt.reported_entry_price",
            self.readiness_receipt["reported_entry_price"],
        )
        try:
            parsed_entry_price = Decimal(reported_entry_price)
        except InvalidOperation as exc:
            raise ValueError("readiness receipt entry price is invalid") from exc
        if not parsed_entry_price.is_finite() or parsed_entry_price <= 0:
            raise ValueError("readiness receipt entry price must be finite and positive")
        _require_positive_int(
            "readiness_receipt.request_generation",
            self.readiness_receipt["request_generation"],
        )
        _require_positive_int(
            "readiness_receipt.mode_source_generation",
            self.readiness_receipt["mode_source_generation"],
        )
        for key in (
            "mode_source_timestamp_ns",
            "report_observed_at_ns",
            "completed_at_ns",
            "received_at_ns",
            "requested_at_ns",
            "deadline_ns",
        ):
            _require_nonnegative_int(
                f"readiness_receipt.{key}",
                self.readiness_receipt[key],
            )
        _require_positive_int(
            "readiness_receipt.freshness_ns",
            self.readiness_receipt["freshness_ns"],
        )
        receipt_hash = _require_text(
            "readiness_receipt.evidence_snapshot_hash",
            self.readiness_receipt["evidence_snapshot_hash"],
        )
        if receipt_hash != self.expected_evidence_snapshot_hash:
            raise ValueError("readiness receipt hash does not match expected evidence")
        timestamp_chain = (
            self.readiness_receipt["mode_source_timestamp_ns"],
            self.readiness_receipt["report_observed_at_ns"],
            self.readiness_receipt["completed_at_ns"],
            self.readiness_receipt["received_at_ns"],
            self.readiness_receipt["deadline_ns"],
        )
        if (
            any(later < earlier for earlier, later in zip(timestamp_chain, timestamp_chain[1:]))
            or self.readiness_receipt["requested_at_ns"]
            > self.readiness_receipt["completed_at_ns"]
        ):
            raise ValueError("readiness receipt timestamp order is invalid")
        freshness_ns = self.readiness_receipt["freshness_ns"]
        if (
            self.readiness_receipt["received_at_ns"]
            - self.readiness_receipt["completed_at_ns"]
            > freshness_ns
            or self.readiness_receipt["received_at_ns"]
            - self.readiness_receipt["mode_source_timestamp_ns"]
            > freshness_ns
        ):
            raise ValueError("readiness receipt exceeds its freshness bound")


def _validated_result(raw: object, request: IdentityRepairApplyRequest) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("identity-repair database returned invalid result") from exc
    if type(raw) is not dict:
        raise RuntimeError("identity-repair database returned invalid result")
    if (
        type(raw.get("repair_id")) is not int
        or raw["repair_id"] != request.repair_id
        or type(raw.get("candidate_version")) is not int
        or raw["candidate_version"] != request.expected_candidate_version
        or type(raw.get("evidence_snapshot_hash")) is not str
        or raw["evidence_snapshot_hash"]
        != request.expected_evidence_snapshot_hash
        or raw.get("previous_cache_position_id")
        != request.expected_current_cache_position_id
        or raw.get("cache_position_id") != request.proposed_cache_position_id
        or raw.get("lifecycle_state") != "pending_verification"
        or type(raw.get("journal_trade_id")) is not int
        or raw["journal_trade_id"] <= 0
        or type(raw.get("identity_revision")) is not int
        or raw["identity_revision"]
        != request.expected_journal_identity_revision + 1
    ):
        raise RuntimeError("identity-repair database returned invalid result")
    return raw


def apply_identity_repair(connection, request: IdentityRepairApplyRequest) -> dict[str, Any]:
    """Invoke the sole database-owned CAS and commit only a validated result."""
    if type(request) is not IdentityRepairApplyRequest:
        raise TypeError("request must be an exact IdentityRepairApplyRequest")
    if connection is None or getattr(connection, "closed", 1):
        raise RuntimeError("identity-repair database connection is not open")
    if getattr(connection, "autocommit", None) is not False:
        raise RuntimeError("identity-repair database autocommit must be disabled")

    request = IdentityRepairApplyRequest(
        repair_id=request.repair_id,
        expected_candidate_version=request.expected_candidate_version,
        expected_evidence_snapshot_hash=request.expected_evidence_snapshot_hash,
        expected_candidate_fingerprint=request.expected_candidate_fingerprint,
        expected_journal_identity_revision=request.expected_journal_identity_revision,
        expected_current_cache_position_id=request.expected_current_cache_position_id,
        proposed_cache_position_id=request.proposed_cache_position_id,
        actor=request.actor,
        command_id=request.command_id,
        command_lease_id=request.command_lease_id,
        readiness_receipt=dict(request.readiness_receipt),
    )

    params = (
        request.repair_id,
        request.expected_candidate_version,
        request.expected_evidence_snapshot_hash,
        request.expected_candidate_fingerprint,
        request.expected_journal_identity_revision,
        request.expected_current_cache_position_id,
        request.proposed_cache_position_id,
        request.actor,
        request.command_id,
        request.command_lease_id,
        json.dumps(request.readiness_receipt, sort_keys=True, separators=(",", ":")),
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT public.apply_reconciliation_identity_repair(
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb
                )
                """,
                params,
            )
            row = cursor.fetchone()
        if not row or len(row) != 1:
            raise RuntimeError("identity-repair database returned invalid result")
        result = _validated_result(row[0], request)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


_CLAIM_RESULT_KEYS = frozenset(
    {
        "command_id",
        "lease_id",
        "lease_expires_ts",
        "actor",
        "actor_principal",
        "repair_id",
        "candidate_version",
        "manager_strategy_id",
        "nt_strategy_id",
        "venue",
        "client_id",
        "account_id",
        "position_mode",
        "instrument_id",
        "cache_position_id",
        "opening_order_id",
    },
)


def _validated_claim_result(
    raw: object,
    request: ClaimIdentityRepairCommandRequest,
) -> ClaimIdentityRepairCommandResult:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("identity-repair database returned invalid claim result") from exc
    if type(raw) is not dict or set(raw) != _CLAIM_RESULT_KEYS:
        raise RuntimeError("identity-repair database returned invalid claim result")
    try:
        result = ClaimIdentityRepairCommandResult(
            command_id=raw["command_id"],
            lease_id=raw["lease_id"],
            lease_expires_ts=raw["lease_expires_ts"],
            actor=raw["actor"],
            actor_principal=raw["actor_principal"],
            repair_id=raw["repair_id"],
            candidate_version=raw["candidate_version"],
            manager_strategy_id=raw["manager_strategy_id"],
            nt_strategy_id=raw["nt_strategy_id"],
            venue=raw["venue"],
            client_id=raw["client_id"],
            account_id=raw["account_id"],
            position_mode=raw["position_mode"],
            instrument_id=raw["instrument_id"],
            cache_position_id=raw["cache_position_id"],
            opening_order_id=raw["opening_order_id"],
        )
    except (TypeError, ValueError) as exc:
        raise RuntimeError("identity-repair database returned invalid claim result") from exc
    if (
        result.command_id != request.command_id
        or result.lease_id != request.lease_id
        or result.lease_expires_ts <= time.time()
    ):
        raise RuntimeError("identity-repair database returned invalid claim result")
    return result


def claim_identity_repair_command(
    connection,
    request: ClaimIdentityRepairCommandRequest,
) -> ClaimIdentityRepairCommandResult:
    """Claim one repair command through the executor-only database boundary."""
    if type(request) is not ClaimIdentityRepairCommandRequest:
        raise TypeError("request must be an exact ClaimIdentityRepairCommandRequest")
    if connection is None or getattr(connection, "closed", 1):
        raise RuntimeError("identity-repair database connection is not open")
    if getattr(connection, "autocommit", None) is not False:
        raise RuntimeError("identity-repair database autocommit must be disabled")

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT public.claim_reconciliation_identity_repair_command(%s, %s, %s)
                """,
                (request.command_id, request.lease_id, request.lease_seconds),
            )
            row = cursor.fetchone()
        if not row or len(row) != 1:
            raise RuntimeError("identity-repair database returned invalid claim result")
        result = _validated_claim_result(row[0], request)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
