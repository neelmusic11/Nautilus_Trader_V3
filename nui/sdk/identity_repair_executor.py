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
_VERIFICATION_RECEIPT_KEYS = frozenset(
    {
        "request_id", "client_id", "account_id", "instrument_id",
        "manager_strategy_id", "nt_strategy_id", "venue", "opening_order_id",
        "position_mode", "reported_position_mode", "position_side", "outcome",
        "health", "provenance", "raw_reports", "reported_position_id",
        "quantity", "same_side_report_ids", "committed_position_id",
        "request_generation", "mode_source_generation",
        "mode_source_timestamp_ns", "report_observed_at_ns", "completed_at_ns",
        "received_at_ns", "requested_at_ns", "deadline_ns", "freshness_ns",
    },
)
_VERIFICATION_RAW_REPORT_KEYS = frozenset(
    {
        "account_id", "instrument_id", "position_side", "quantity",
        "venue_position_id", "ts_last", "ts_init",
    },
)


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
class ClaimIdentityRepairVerificationRequest:
    """Exact-ID request for one durable post-commit verification lease."""

    command_id: int
    lease_id: str
    lease_seconds: float | int
    contract_version: int = 1

    def __post_init__(self) -> None:
        if type(self.contract_version) is not int or self.contract_version != 1:
            raise ValueError("verification claim contract_version must be the built-in int 1")
        _require_positive_int("command_id", self.command_id)
        _require_text("lease_id", self.lease_id)
        if len(self.lease_id) > _MAX_CLAIM_LEASE_ID_LENGTH:
            raise ValueError("lease_id exceeds the verification claim API bound")
        if type(self.lease_seconds) not in (int, float):
            raise TypeError("lease_seconds must be a built-in finite positive number")
        if not math.isfinite(self.lease_seconds) or not 0 < self.lease_seconds <= _MAX_CLAIM_LEASE_SECONDS:
            raise ValueError("lease_seconds is outside the verification claim API bound")


@dataclass(frozen=True)
class ClaimIdentityRepairVerificationResult:
    command_id: int
    lease_id: str
    lease_expires_ts: float | int
    verification_attempt: int
    repair_id: int
    candidate_version: int
    actor: str
    manager_strategy_id: str
    nt_strategy_id: str
    venue: str
    client_id: str
    account_id: str
    position_mode: str
    position_side: str
    instrument_id: str
    cache_position_id: str
    opening_order_id: str
    identity_revision: int

    def __post_init__(self) -> None:
        _require_positive_int("command_id", self.command_id)
        _require_text("lease_id", self.lease_id)
        if type(self.lease_expires_ts) not in (int, float) or not math.isfinite(
            self.lease_expires_ts,
        ):
            raise TypeError("lease_expires_ts must be a built-in finite number")
        _require_positive_int("verification_attempt", self.verification_attempt)
        if self.verification_attempt > 5:
            raise ValueError("verification attempt exceeds the durable bound")
        _require_positive_int("repair_id", self.repair_id)
        _require_positive_int("candidate_version", self.candidate_version)
        _require_positive_int("identity_revision", self.identity_revision)
        for name in (
            "actor",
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
            raise ValueError("verification claim position mode is not repair-eligible")
        _require_text("position_side", self.position_side)
        if self.position_side not in {"LONG", "SHORT"}:
            raise ValueError("verification claim side is not non-flat")


@dataclass(frozen=True)
class FinalizeIdentityRepairVerificationRequest:
    """One exact, leased verification classification."""

    command_id: int
    lease_id: str
    verification_attempt: int
    outcome: str
    readiness_receipt: dict[str, Any]
    error_detail: str = ""
    contract_version: int = 1

    def __post_init__(self) -> None:
        if type(self.contract_version) is not int or self.contract_version != 1:
            raise ValueError("verification finalizer contract_version must be the built-in int 1")
        _require_positive_int("command_id", self.command_id)
        _require_text("lease_id", self.lease_id)
        if len(self.lease_id) > _MAX_CLAIM_LEASE_ID_LENGTH:
            raise ValueError("lease_id exceeds the verification finalizer API bound")
        _require_positive_int("verification_attempt", self.verification_attempt)
        if self.verification_attempt > 5:
            raise ValueError("verification_attempt exceeds the durable bound")
        _require_text("outcome", self.outcome)
        if self.outcome not in {"verified", "failed", "unproven"}:
            raise ValueError("verification outcome is invalid")
        if type(self.error_detail) is not str:
            raise TypeError("error_detail must be a built-in str")
        if type(self.readiness_receipt) is not dict:
            raise TypeError("readiness_receipt must be a built-in dict")
        if not _VERIFICATION_RECEIPT_KEYS.issubset(self.readiness_receipt):
            raise ValueError("verification readiness_receipt is incomplete")
        for name in (
            "request_id", "client_id", "account_id", "instrument_id",
            "manager_strategy_id", "nt_strategy_id", "venue", "opening_order_id",
            "position_mode", "reported_position_mode", "position_side", "outcome",
            "health",
        ):
            _require_text(
                f"readiness_receipt.{name}",
                self.readiness_receipt[name],
            )
        if self.readiness_receipt["position_mode"] not in {"HEDGING", "NETTING"}:
            raise ValueError("verification receipt position mode is not repair-eligible")
        _require_positive_int(
            "readiness_receipt.request_generation",
            self.readiness_receipt["request_generation"],
        )
        for name in ("received_at_ns", "requested_at_ns", "deadline_ns"):
            _require_nonnegative_int(
                f"readiness_receipt.{name}",
                self.readiness_receipt[name],
            )
        _require_positive_int(
            "readiness_receipt.freshness_ns",
            self.readiness_receipt["freshness_ns"],
        )
        if (
            self.readiness_receipt["requested_at_ns"]
            > self.readiness_receipt["deadline_ns"]
            or self.readiness_receipt["received_at_ns"]
            > self.readiness_receipt["deadline_ns"]
        ):
            raise ValueError("verification receipt local timestamp order is invalid")
        provenance = self.readiness_receipt["provenance"]
        raw_reports = self.readiness_receipt["raw_reports"]
        if type(provenance) is not list or any(type(value) is not str for value in provenance):
            raise TypeError("verification provenance must be a list of built-in strings")
        if type(raw_reports) is not list:
            raise TypeError("verification raw reports must be a built-in list")
        committed = _require_text(
            "readiness_receipt.committed_position_id",
            self.readiness_receipt.get("committed_position_id"),
        )
        same_side = self.readiness_receipt.get("same_side_report_ids")
        if (
            type(same_side) is not list
            or any(type(value) is not str or not value.strip() for value in same_side)
        ):
            raise TypeError("same_side_report_ids must be a list of non-empty built-in strings")
        if self.outcome in {"verified", "failed"} and len(same_side) != 1:
            raise ValueError("terminal verification requires exactly one same-side report")
        if self.outcome == "verified" and same_side[0] != committed:
            raise ValueError("verified evidence does not match the committed identity")
        if self.outcome == "failed" and same_side[0] == committed:
            raise ValueError("failed evidence does not contradict the committed identity")
        if self.outcome not in {"verified", "failed"}:
            return

        if self.readiness_receipt["reported_position_mode"] != self.readiness_receipt["position_mode"]:
            raise ValueError("terminal verification reported mode does not match pinned mode")
        if self.readiness_receipt["outcome"] != "COMPLETE":
            raise ValueError("terminal verification outcome is not complete")
        if self.readiness_receipt["health"] != "HEALTHY":
            raise ValueError("terminal verification health is not healthy")
        if not raw_reports or len(raw_reports) != len(provenance):
            raise ValueError("terminal verification requires one provenance per raw report")
        if any(value != "NATIVE" for value in provenance):
            raise ValueError("terminal verification provenance is not raw-native")
        for name in ("mode_source_generation",):
            _require_positive_int(
                f"readiness_receipt.{name}",
                self.readiness_receipt[name],
            )
        for name in (
            "mode_source_timestamp_ns", "report_observed_at_ns", "completed_at_ns",
        ):
            _require_nonnegative_int(
                f"readiness_receipt.{name}",
                self.readiness_receipt[name],
            )
        expected_side = self.readiness_receipt["position_side"]
        if expected_side not in {"LONG", "SHORT"}:
            raise ValueError("terminal verification side is not non-flat")
        seen_ids: set[str] = set()
        seen_sides: set[str] = set()
        derived_same_side: list[dict[str, Any]] = []
        for report in raw_reports:
            if type(report) is not dict or set(report) != _VERIFICATION_RAW_REPORT_KEYS:
                raise TypeError("terminal verification raw report shape is invalid")
            if (
                report["account_id"] != self.readiness_receipt["account_id"]
                or report["instrument_id"] != self.readiness_receipt["instrument_id"]
            ):
                raise ValueError("terminal verification raw report scope is invalid")
            report_side = _require_text("raw_report.position_side", report["position_side"])
            if report_side not in {"LONG", "SHORT"} or report_side in seen_sides:
                raise ValueError("terminal verification raw report side is invalid")
            report_id = _require_text("raw_report.venue_position_id", report["venue_position_id"])
            if report_id in seen_ids:
                raise ValueError("terminal verification raw report identity is duplicated")
            quantity = _require_text("raw_report.quantity", report["quantity"])
            try:
                parsed_quantity = Decimal(quantity)
            except InvalidOperation as exc:
                raise ValueError("terminal verification raw report quantity is invalid") from exc
            if not parsed_quantity.is_finite() or parsed_quantity <= 0:
                raise ValueError("terminal verification raw report quantity must be positive")
            for name in ("ts_last", "ts_init"):
                _require_nonnegative_int(f"raw_report.{name}", report[name])
            if not (
                self.readiness_receipt["mode_source_timestamp_ns"] <= report["ts_last"]
                <= report["ts_init"] <= self.readiness_receipt["completed_at_ns"]
            ):
                raise ValueError("terminal verification raw report timestamp order is invalid")
            seen_ids.add(report_id)
            seen_sides.add(report_side)
            if report_side == expected_side:
                derived_same_side.append(report)
        if self.outcome == "failed" and committed in seen_ids:
            raise ValueError(
                "failed verification is invalid while the committed identity remains present",
            )
        if len(derived_same_side) != 1 or same_side != [derived_same_side[0]["venue_position_id"]]:
            raise ValueError("terminal verification same-side evidence is invalid")
        if self.readiness_receipt["reported_position_id"] != same_side[0]:
            raise ValueError("terminal verification reported identity is not the same-side identity")
        if self.readiness_receipt["quantity"] != derived_same_side[0]["quantity"]:
            raise ValueError("terminal verification reported quantity is not the same-side quantity")
        if self.readiness_receipt["report_observed_at_ns"] != derived_same_side[0]["ts_last"]:
            raise ValueError("terminal verification report timestamp is not the same-side timestamp")
        if not (
            self.readiness_receipt["mode_source_timestamp_ns"]
            <= self.readiness_receipt["report_observed_at_ns"]
            <= self.readiness_receipt["completed_at_ns"]
            <= self.readiness_receipt["received_at_ns"]
        ):
            raise ValueError("terminal verification timestamp order is invalid")
        if (
            self.readiness_receipt["received_at_ns"]
            - self.readiness_receipt["completed_at_ns"]
            > self.readiness_receipt["freshness_ns"]
            or self.readiness_receipt["received_at_ns"]
            - self.readiness_receipt["mode_source_timestamp_ns"]
            > self.readiness_receipt["freshness_ns"]
        ):
            raise ValueError("terminal verification evidence is stale")


@dataclass(frozen=True)
class RecoverIdentityRepairCommandRequest:
    """Exact-ID recovery request for an exhausted durable repair lease."""

    command_id: int
    contract_version: int = 1

    def __post_init__(self) -> None:
        if type(self.contract_version) is not int or self.contract_version != 1:
            raise ValueError("recovery contract_version must be the built-in int 1")
        _require_positive_int("command_id", self.command_id)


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


_VERIFICATION_CLAIM_RESULT_KEYS = frozenset(
    {
        "command_id",
        "lease_id",
        "lease_expires_ts",
        "verification_attempt",
        "repair_id",
        "candidate_version",
        "actor",
        "manager_strategy_id",
        "nt_strategy_id",
        "venue",
        "client_id",
        "account_id",
        "position_mode",
        "position_side",
        "instrument_id",
        "cache_position_id",
        "opening_order_id",
        "identity_revision",
    },
)


def _validated_verification_claim_result(
    raw: object,
    request: ClaimIdentityRepairVerificationRequest,
) -> ClaimIdentityRepairVerificationResult:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("identity-repair database returned invalid verification claim") from exc
    if type(raw) is not dict or set(raw) != _VERIFICATION_CLAIM_RESULT_KEYS:
        raise RuntimeError("identity-repair database returned invalid verification claim")
    try:
        result = ClaimIdentityRepairVerificationResult(**raw)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("identity-repair database returned invalid verification claim") from exc
    if (
        result.command_id != request.command_id
        or result.lease_id != request.lease_id
        or result.lease_expires_ts <= time.time()
    ):
        raise RuntimeError("identity-repair database returned invalid verification claim")
    return result


def claim_identity_repair_verification(
    connection,
    request: ClaimIdentityRepairVerificationRequest,
) -> ClaimIdentityRepairVerificationResult:
    """Claim one exact durable verification record through its owner API."""
    if type(request) is not ClaimIdentityRepairVerificationRequest:
        raise TypeError("request must be an exact ClaimIdentityRepairVerificationRequest")
    if connection is None or getattr(connection, "closed", 1):
        raise RuntimeError("identity-repair database connection is not open")
    if getattr(connection, "autocommit", None) is not False:
        raise RuntimeError("identity-repair database autocommit must be disabled")
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT public.claim_reconciliation_identity_repair_verification(%s, %s, %s)
                """,
                (request.command_id, request.lease_id, request.lease_seconds),
            )
            row = cursor.fetchone()
        if not row or len(row) != 1:
            raise RuntimeError("identity-repair database returned invalid verification claim")
        result = _validated_verification_claim_result(row[0], request)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


_VERIFICATION_RESULT_KEYS = frozenset(
    {
        "command_id",
        "repair_id",
        "candidate_version",
        "verification_state",
        "verification_attempts",
        "lifecycle_state",
    },
)


def _validated_verification_result(
    raw: object,
    request: FinalizeIdentityRepairVerificationRequest,
) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("identity-repair database returned invalid verification result") from exc
    if type(raw) is not dict or set(raw) != _VERIFICATION_RESULT_KEYS:
        raise RuntimeError("identity-repair database returned invalid verification result")
    expected_states = {
        "verified": {"verified"},
        "failed": {"failed"},
        "unproven": {"pending", "manual_review_required"},
    }[request.outcome]
    expected_lifecycle = {
        "verified": {"operator_repaired", "auto_repaired"},
        "failed": {"verification_failed"},
        "unproven": {"pending_verification"},
    }[request.outcome]
    if (
        type(raw.get("command_id")) is not int
        or raw["command_id"] != request.command_id
        or type(raw.get("repair_id")) is not int
        or raw["repair_id"] <= 0
        or type(raw.get("candidate_version")) is not int
        or raw["candidate_version"] <= 0
        or raw.get("verification_state") not in expected_states
        or type(raw.get("verification_attempts")) is not int
        or raw["verification_attempts"] != request.verification_attempt
        or (
            request.outcome == "unproven"
            and (
                (raw["verification_state"] == "manual_review_required")
                != (raw["verification_attempts"] == 5)
            )
        )
        or raw.get("lifecycle_state") not in expected_lifecycle
    ):
        raise RuntimeError("identity-repair database returned invalid verification result")
    return raw


def finalize_identity_repair_verification(
    connection,
    request: FinalizeIdentityRepairVerificationRequest,
) -> dict[str, Any]:
    """Finalize or durably defer one exact verification lease."""
    if type(request) is not FinalizeIdentityRepairVerificationRequest:
        raise TypeError("request must be an exact FinalizeIdentityRepairVerificationRequest")
    if connection is None or getattr(connection, "closed", 1):
        raise RuntimeError("identity-repair database connection is not open")
    if getattr(connection, "autocommit", None) is not False:
        raise RuntimeError("identity-repair database autocommit must be disabled")
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT public.finalize_reconciliation_identity_repair_verification(
                    %s, %s, %s, %s, %s, %s::jsonb
                )
                """,
                (
                    request.command_id,
                    request.lease_id,
                    request.verification_attempt,
                    request.outcome,
                    request.error_detail,
                    json.dumps(request.readiness_receipt, sort_keys=True, separators=(",", ":")),
                ),
            )
            row = cursor.fetchone()
        if not row or len(row) != 1:
            raise RuntimeError("identity-repair database returned invalid verification result")
        result = _validated_verification_result(row[0], request)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


_RECOVERY_RESULT_KEYS = frozenset(
    {
        "command_id",
        "repair_id",
        "recovery_stage",
        "command_status",
        "verification_state",
        "candidate_lifecycle",
    },
)


def recover_identity_repair_command(
    connection,
    request: RecoverIdentityRepairCommandRequest,
) -> dict[str, Any]:
    """Recover only an executor-owned exhausted apply or verification lease."""
    if type(request) is not RecoverIdentityRepairCommandRequest:
        raise TypeError("request must be an exact RecoverIdentityRepairCommandRequest")
    if connection is None or getattr(connection, "closed", 1):
        raise RuntimeError("identity-repair database connection is not open")
    if getattr(connection, "autocommit", None) is not False:
        raise RuntimeError("identity-repair database autocommit must be disabled")
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT public.recover_reconciliation_identity_repair_command(%s)",
                (request.command_id,),
            )
            row = cursor.fetchone()
        if not row or len(row) != 1:
            raise RuntimeError("identity-repair database returned invalid recovery result")
        raw = row[0]
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except (TypeError, ValueError) as exc:
                raise RuntimeError("identity-repair database returned invalid recovery result") from exc
        if type(raw) is not dict or set(raw) != _RECOVERY_RESULT_KEYS:
            raise RuntimeError("identity-repair database returned invalid recovery result")
        if (
            type(raw.get("command_id")) is not int
            or raw["command_id"] != request.command_id
            or type(raw.get("repair_id")) is not int
            or raw["repair_id"] <= 0
            or raw.get("recovery_stage") not in {"apply", "verification"}
        ):
            raise RuntimeError("identity-repair database returned invalid recovery result")
        if raw["recovery_stage"] == "apply":
            valid = (
                raw.get("command_status") == "failed"
                and raw.get("verification_state") is None
                and raw.get("candidate_lifecycle") in {"queued_auto", "needs_decision"}
            )
        else:
            valid = (
                raw.get("command_status") == "done"
                and raw.get("verification_state") == "manual_review_required"
                and raw.get("candidate_lifecycle") == "pending_verification"
            )
        if not valid:
            raise RuntimeError("identity-repair database returned invalid recovery result")
        connection.commit()
        return raw
    except Exception:
        connection.rollback()
        raise
