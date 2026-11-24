"""Strict client for durable reconciliation identity-repair observations.

The bridge supplies evidence, but it never writes candidate tables directly.
This module canonicalizes the material proof and invokes only the versioned
database observation function.  Receipt timestamps are deliberately excluded
from the material hash so an unchanged observation increments recurrence
metadata without changing ``candidate_version``.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from decimal import InvalidOperation
import hashlib
import json
from typing import Any


_CONTRACT_VERSION = 1
_POSTGRES_BIGINT_MAX = 2**63 - 1
_NUMERIC_30_12_INTEGER_DIGITS = 18
_NUMERIC_30_12_FRACTIONAL_DIGITS = 12


def _positive_int(name: str, value: object) -> int:
    if type(value) is not int or value <= 0:
        raise TypeError(f"{name} must be a positive non-Boolean int")
    return value


def _positive_bigint(name: str, value: object) -> int:
    value = _positive_int(name, value)
    if value > _POSTGRES_BIGINT_MAX:
        raise ValueError(f"{name} must fit a PostgreSQL BIGINT")
    return value


def _nonnegative_int(name: str, value: object) -> int:
    if type(value) is not int or value < 0:
        raise TypeError(f"{name} must be a nonnegative non-Boolean int")
    return value


def _text(name: str, value: object) -> str:
    if type(value) is not str or not value.strip():
        raise TypeError(f"{name} must be a non-empty built-in str")
    return value.strip()


def _optional_text(name: str, value: object) -> str | None:
    if value is None:
        return None
    return _text(name, value)


def _decimal_text(name: str, value: object, *, positive: bool = False) -> str:
    raw = _text(name, value)
    try:
        parsed = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"{name} must be a finite decimal") from exc
    if not parsed.is_finite() or (positive and parsed <= 0):
        raise ValueError(f"{name} must be a finite positive decimal")
    parts = parsed.as_tuple()
    digits = list(parts.digits)
    exponent = parts.exponent
    while len(digits) > 1 and exponent < 0 and digits[-1] == 0:
        digits.pop()
        exponent += 1
    integer_digits = max(len(digits) + exponent, 1)
    fractional_digits = max(-exponent, 0)
    if (
        integer_digits > _NUMERIC_30_12_INTEGER_DIGITS
        or fractional_digits > _NUMERIC_30_12_FRACTIONAL_DIGITS
    ):
        raise ValueError(f"{name} must fit PostgreSQL NUMERIC(30,12)")
    canonical = Decimal((parts.sign, tuple(digits), exponent))
    normalized = format(canonical, "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    return "0" if normalized in {"-0", ""} else normalized


def _framed_hash(domain: str, values: tuple[str | None, ...]) -> str:
    framed = [domain]
    for value in values:
        if value is None:
            framed.append("-1:")
            continue
        encoded = value.encode("utf-8")
        framed.append(f"{len(encoded)}:{value}")
    digest = hashlib.sha256("".join(framed).encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


@dataclass(frozen=True)
class IdentityRepairObservationRequest:
    manager_strategy_id: str
    nt_strategy_id: str
    venue: str
    account_id: str
    position_mode: str
    readiness_client_id: str
    cache_position_id: str
    cache_opening_client_order_id: str
    reported_position_id: str
    cache_instrument_id: str
    cache_direction: str
    cache_quantity: str
    reported_quantity: str
    reported_position_side: str
    cache_entry_price: str
    reported_entry_price: str
    outcome: str
    health: str
    provenance: tuple[str, ...]
    request_id: str
    request_generation: int
    mode_source_generation: int
    mode_source_timestamp_ns: int
    requested_at_ns: int
    reported_observed_at_ns: int
    completed_at_ns: int
    readiness_evidence_received_at_ns: int
    deadline_ns: int
    freshness_ns: int
    journal_trade_id: int
    journal_cache_position_id: str
    journal_declared_position_mode: str
    journal_position_mode_source: str
    journal_opening_client_order_id: str
    journal_opening_venue_order_id: str | None
    journal_direction: str
    journal_quantity: str
    journal_entry_price: str
    journal_identity_revision: int

    def __post_init__(self) -> None:
        for name in (
            "manager_strategy_id",
            "nt_strategy_id",
            "venue",
            "account_id",
            "readiness_client_id",
            "cache_position_id",
            "cache_opening_client_order_id",
            "reported_position_id",
            "cache_instrument_id",
            "cache_direction",
            "reported_position_side",
            "journal_cache_position_id",
            "journal_declared_position_mode",
            "journal_position_mode_source",
            "journal_opening_client_order_id",
            "journal_direction",
        ):
            _text(name, getattr(self, name))
        mode = _text("position_mode", self.position_mode).upper()
        if mode not in {"HEDGING", "NETTING"}:
            raise ValueError("position_mode must be HEDGING or NETTING")
        if _text("outcome", self.outcome) != "COMPLETE":
            raise ValueError("observation outcome must be COMPLETE")
        if _text("health", self.health) != "HEALTHY":
            raise ValueError("observation health must be HEALTHY")
        for name in ("cache_direction", "reported_position_side", "journal_direction"):
            if _text(name, getattr(self, name)).upper() not in {"LONG", "SHORT"}:
                raise ValueError(f"{name} must be LONG or SHORT")
        if (
            type(self.provenance) is not tuple
            or not self.provenance
            or any(type(value) is not str or value != "NATIVE" for value in self.provenance)
        ):
            raise ValueError("observation provenance must be raw-native")
        if self.reported_position_id != self.cache_position_id:
            raise ValueError("reported identity must equal the cache identity")
        if self.journal_cache_position_id == self.cache_position_id:
            raise ValueError("observation must describe an identity mismatch")
        _decimal_text("cache_quantity", self.cache_quantity, positive=True)
        _decimal_text("reported_quantity", self.reported_quantity, positive=True)
        _decimal_text("cache_entry_price", self.cache_entry_price, positive=True)
        _decimal_text("reported_entry_price", self.reported_entry_price, positive=True)
        _decimal_text("journal_quantity", self.journal_quantity, positive=True)
        _decimal_text("journal_entry_price", self.journal_entry_price, positive=True)
        _text("request_id", self.request_id)
        _positive_int("request_generation", self.request_generation)
        _positive_int("mode_source_generation", self.mode_source_generation)
        _nonnegative_int("mode_source_timestamp_ns", self.mode_source_timestamp_ns)
        _nonnegative_int("requested_at_ns", self.requested_at_ns)
        _nonnegative_int("reported_observed_at_ns", self.reported_observed_at_ns)
        _nonnegative_int("completed_at_ns", self.completed_at_ns)
        _nonnegative_int(
            "readiness_evidence_received_at_ns",
            self.readiness_evidence_received_at_ns,
        )
        if self.reported_observed_at_ns > self.readiness_evidence_received_at_ns:
            raise ValueError("observation receipt precedes the native report")
        _nonnegative_int("deadline_ns", self.deadline_ns)
        _positive_int("freshness_ns", self.freshness_ns)
        if not (
            self.mode_source_timestamp_ns
            <= self.reported_observed_at_ns
            <= self.completed_at_ns
            <= self.readiness_evidence_received_at_ns
            <= self.deadline_ns
        ) or self.requested_at_ns > self.completed_at_ns:
            raise ValueError("observation readiness timestamp order is invalid")
        if (
            self.readiness_evidence_received_at_ns - self.completed_at_ns > self.freshness_ns
            or self.readiness_evidence_received_at_ns - self.mode_source_timestamp_ns
            > self.freshness_ns
        ):
            raise ValueError("observation readiness receipt exceeds freshness bound")
        _positive_bigint("journal_trade_id", self.journal_trade_id)
        _positive_bigint("journal_identity_revision", self.journal_identity_revision)
        _optional_text(
            "journal_opening_venue_order_id",
            self.journal_opening_venue_order_id,
        )

    @property
    def evidence_snapshot(self) -> dict[str, Any]:
        return {
            "contract_version": _CONTRACT_VERSION,
            "manager_strategy_id": _text("manager_strategy_id", self.manager_strategy_id),
            "nt_strategy_id": _text("nt_strategy_id", self.nt_strategy_id),
            "venue": _text("venue", self.venue).upper(),
            "account_id": _text("account_id", self.account_id),
            "position_mode": _text("position_mode", self.position_mode).upper(),
            "readiness_client_id": _text("readiness_client_id", self.readiness_client_id),
            "cache_position_id": _text("cache_position_id", self.cache_position_id),
            "cache_opening_client_order_id": _text(
                "cache_opening_client_order_id",
                self.cache_opening_client_order_id,
            ),
            "reported_position_id": _text("reported_position_id", self.reported_position_id),
            "cache_instrument_id": _text("cache_instrument_id", self.cache_instrument_id),
            "cache_direction": _text("cache_direction", self.cache_direction).upper(),
            "cache_quantity": _decimal_text(
                "cache_quantity",
                self.cache_quantity,
                positive=True,
            ),
            "reported_quantity": _decimal_text(
                "reported_quantity",
                self.reported_quantity,
                positive=True,
            ),
            "reported_position_side": _text(
                "reported_position_side",
                self.reported_position_side,
            ).upper(),
            "cache_entry_price": _decimal_text(
                "cache_entry_price",
                self.cache_entry_price,
                positive=True,
            ),
            "reported_entry_price": _decimal_text(
                "reported_entry_price",
                self.reported_entry_price,
                positive=True,
            ),
            "outcome": "COMPLETE",
            "health": "HEALTHY",
            "provenance": ["NATIVE" for _ in self.provenance],
            "journal_trade_id": _positive_bigint(
                "journal_trade_id",
                self.journal_trade_id,
            ),
            "journal_cache_position_id": _text(
                "journal_cache_position_id",
                self.journal_cache_position_id,
            ),
            "journal_declared_position_mode": _text(
                "journal_declared_position_mode",
                self.journal_declared_position_mode,
            ).upper(),
            "journal_position_mode_source": _text(
                "journal_position_mode_source",
                self.journal_position_mode_source,
            ),
            "journal_opening_client_order_id": _text(
                "journal_opening_client_order_id",
                self.journal_opening_client_order_id,
            ),
            "journal_opening_venue_order_id": _optional_text(
                "journal_opening_venue_order_id",
                self.journal_opening_venue_order_id,
            ),
            "journal_direction": _text("journal_direction", self.journal_direction).upper(),
            "journal_quantity": _decimal_text(
                "journal_quantity",
                self.journal_quantity,
                positive=True,
            ),
            "journal_entry_price": _decimal_text(
                "journal_entry_price",
                self.journal_entry_price,
                positive=True,
            ),
            "journal_identity_revision": _positive_bigint(
                "journal_identity_revision",
                self.journal_identity_revision,
            ),
        }

    @property
    def candidate_fingerprint(self) -> str:
        snapshot = self.evidence_snapshot
        return _framed_hash(
            "identity-repair-candidate-v1",
            tuple(
                snapshot[key]
                for key in (
                    "manager_strategy_id",
                    "venue",
                    "account_id",
                    "position_mode",
                    "cache_position_id",
                )
            ) + (self.evidence_snapshot_hash,),
        )

    @property
    def evidence_snapshot_hash(self) -> str:
        snapshot = self.evidence_snapshot
        ordered_keys = (
            "contract_version",
            "manager_strategy_id",
            "nt_strategy_id",
            "venue",
            "account_id",
            "position_mode",
            "readiness_client_id",
            "cache_position_id",
            "cache_opening_client_order_id",
            "reported_position_id",
            "cache_instrument_id",
            "cache_direction",
            "cache_quantity",
            "reported_quantity",
            "reported_position_side",
            "cache_entry_price",
            "reported_entry_price",
            "outcome",
            "health",
            "journal_trade_id",
            "journal_cache_position_id",
            "journal_declared_position_mode",
            "journal_position_mode_source",
            "journal_opening_client_order_id",
            "journal_opening_venue_order_id",
            "journal_direction",
            "journal_quantity",
            "journal_entry_price",
            "journal_identity_revision",
        )
        values = tuple(
            None if snapshot[key] is None else str(snapshot[key])
            for key in ordered_keys
        ) + tuple(snapshot["provenance"])
        return _framed_hash("identity-repair-evidence-v1", values)

    def to_database_payload(self) -> dict[str, Any]:
        return {
            "contract_version": _CONTRACT_VERSION,
            "evidence_snapshot": self.evidence_snapshot,
            "evidence_snapshot_hash": self.evidence_snapshot_hash,
            "candidate_fingerprint": self.candidate_fingerprint,
            "readiness_receipt": {
                "request_id": _text("request_id", self.request_id),
                "client_id": _text("readiness_client_id", self.readiness_client_id),
                "account_id": _text("account_id", self.account_id),
                "instrument_id": _text("cache_instrument_id", self.cache_instrument_id),
                "position_mode": _text("position_mode", self.position_mode).upper(),
                "reported_position_id": _text(
                    "reported_position_id",
                    self.reported_position_id,
                ),
                "position_side": _text(
                    "reported_position_side",
                    self.reported_position_side,
                ).upper(),
                "quantity": _decimal_text(
                    "reported_quantity",
                    self.reported_quantity,
                    positive=True,
                ),
                "reported_entry_price": _decimal_text(
                    "reported_entry_price",
                    self.reported_entry_price,
                    positive=True,
                ),
                "request_generation": _positive_int(
                    "request_generation",
                    self.request_generation,
                ),
                "mode_source_generation": _positive_int(
                    "mode_source_generation",
                    self.mode_source_generation,
                ),
                "mode_source_timestamp_ns": _nonnegative_int(
                    "mode_source_timestamp_ns",
                    self.mode_source_timestamp_ns,
                ),
                "requested_at_ns": _nonnegative_int("requested_at_ns", self.requested_at_ns),
                "report_observed_at_ns": _nonnegative_int(
                    "reported_observed_at_ns",
                    self.reported_observed_at_ns,
                ),
                "completed_at_ns": _nonnegative_int("completed_at_ns", self.completed_at_ns),
                "received_at_ns": _nonnegative_int(
                    "readiness_evidence_received_at_ns",
                    self.readiness_evidence_received_at_ns,
                ),
                "deadline_ns": _nonnegative_int("deadline_ns", self.deadline_ns),
                "freshness_ns": _positive_int("freshness_ns", self.freshness_ns),
                "outcome": "COMPLETE",
                "health": "HEALTHY",
                "provenance": ["NATIVE" for _ in self.provenance],
            },
        }

    def to_database_payload_json(self) -> str:
        return json.dumps(
            self.to_database_payload(),
            sort_keys=True,
            separators=(",", ":"),
        )


def _validated_result(
    raw: object,
    request: IdentityRepairObservationRequest,
) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("identity-repair observation database returned invalid result") from exc
    if type(raw) is not dict or (
        type(raw.get("repair_id")) is not int
        or raw["repair_id"] <= 0
        or type(raw.get("candidate_version")) is not int
        or raw["candidate_version"] <= 0
        or type(raw.get("observation_sequence")) is not int
        or raw["observation_sequence"] <= 0
        or type(raw.get("occurrence_count")) is not int
        or raw["occurrence_count"] <= 0
        or raw.get("lifecycle_state") not in {"detected", "queued_auto", "needs_decision"}
        or raw.get("evidence_snapshot_hash") != request.evidence_snapshot_hash
        or raw.get("candidate_fingerprint") != request.candidate_fingerprint
    ):
        raise RuntimeError("identity-repair observation database returned invalid result")
    return raw


def record_identity_repair_observation(
    connection,
    request: IdentityRepairObservationRequest,
) -> dict[str, Any]:
    """Persist one observation through the dedicated database function only."""
    if type(request) is not IdentityRepairObservationRequest:
        raise TypeError("request must be an exact IdentityRepairObservationRequest")
    if connection is None or getattr(connection, "closed", 1):
        raise RuntimeError("identity-repair observation database connection is not open")
    if getattr(connection, "autocommit", None) is not False:
        raise RuntimeError("identity-repair observation database autocommit must be disabled")

    request = IdentityRepairObservationRequest(**{
        field: getattr(request, field)
        for field in request.__dataclass_fields__
    })
    payload = request.to_database_payload_json()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT public.record_reconciliation_identity_repair_observation(%s::jsonb)",
                (payload,),
            )
            row = cursor.fetchone()
        if not row or len(row) != 1:
            raise RuntimeError("identity-repair observation database returned invalid result")
        result = _validated_result(row[0], request)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
