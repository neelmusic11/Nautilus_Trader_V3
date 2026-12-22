"""Pure PF7.1 versioned projection, export and receipt contracts.

This module is deliberately transport- and persistence-free.  It accepts
already-derived projection data and already-observed command/recovery facts;
it never calculates accounting values, queries a database, contacts a venue,
or dispatches an operation.  Future API routes may adapt durable rows to these
contracts, but this static seam is not a route or a runtime authority.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any


CONTRACT_ID = "V4-PF7.1"
SCHEMA_VERSION = "1.0.0"

PROJECTION_STATES = frozenset({"fresh", "stale", "unknown", "error"})
COMMAND_STATES = frozenset(
    {"queued", "claimed", "dispatched", "uncertain", "verified", "failed"}
)
RECOVERY_OUTCOMES = frozenset({"RECONCILE_ONLY", "VERIFIED", "UNCERTAIN", "FAILED"})
RECOVERY_VERIFICATION_STATES = frozenset({"observed", "verified", "unknown", "failed"})

_COMMAND_OUTCOME_BY_STATE = {
    "queued": "QUEUED",
    "claimed": "CLAIMED",
    "dispatched": "DISPATCHED",
    "uncertain": "UNCERTAIN",
    "verified": "VERIFIED",
    "failed": "FAILED",
}
_RECOVERY_VERIFICATION_BY_OUTCOME = {
    "RECONCILE_ONLY": "observed",
    "VERIFIED": "verified",
    "UNCERTAIN": "unknown",
    "FAILED": "failed",
}


def _required_text(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be non-empty text")
    return value


def _timestamp(name: str, value: Any, *, allow_none: bool = False) -> int | None:
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer timestamp")
    return value


def _mapping(name: str, value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be an object")
    return value


def _read_only_source(source: Any) -> dict[str, Any]:
    source_map = _mapping("source", source)
    kind = _required_text("source.kind", source_map.get("kind"))
    if kind.strip().lower() == "live_trades":
        raise ValueError("source.kind live_trades is not authoritative")
    if source_map.get("read_only") is not True:
        raise ValueError("source.read_only must be true")
    for key, value in source_map.items():
        if isinstance(value, str) and value.strip().lower() == "live_trades":
            raise ValueError(f"source.{key} live_trades is not authoritative")
    return deepcopy(dict(source_map))


def build_projection_envelope(
    *,
    resource: str,
    method: str,
    method_version: str,
    as_of_ms: int | None,
    state: str,
    source: Mapping[str, Any],
    payload: Mapping[str, Any] | None,
    reason: str | None,
) -> dict[str, Any]:
    """Build one explicit versioned projection envelope.

    ``payload`` is an already-calculated, immutable projection.  The function
    only validates and copies it; it never derives a metric or substitutes a
    stale/unknown value with zero.
    """
    resource = _required_text("resource", resource)
    method = _required_text("method", method)
    method_version = _required_text("method_version", method_version)
    state = _required_text("state", state)
    if state not in PROJECTION_STATES:
        raise ValueError(f"unsupported projection state: {state}")
    as_of_ms = _timestamp("as_of_ms", as_of_ms, allow_none=True)
    source_copy = _read_only_source(source)

    if reason is not None:
        reason = _required_text("reason", reason)
    if state == "fresh":
        if not isinstance(payload, Mapping):
            raise ValueError("fresh projection payload is required")
        payload_map = _mapping("payload", payload)
        metrics = _mapping("payload.metrics", payload_map.get("metrics"))
        for metric_name, metric in metrics.items():
            _required_text("metric name", metric_name)
            metric_map = _mapping(f"metric {metric_name}", metric)
            _required_text("metric.state", metric_map.get("state"))
            if metric_map.get("reason") is not None:
                _required_text("metric.reason", metric_map["reason"])
        if reason is not None:
            raise ValueError("fresh projection cannot carry an error reason")
    else:
        if payload is not None:
            raise ValueError(f"{state} projection cannot expose a payload")
        if reason is None:
            raise ValueError(f"{state} projection requires a reason")

    return {
        "contract": CONTRACT_ID,
        "schema_version": SCHEMA_VERSION,
        "resource": resource,
        "method": method,
        "method_version": method_version,
        "as_of_ms": as_of_ms,
        "state": state,
        "source": source_copy,
        "payload": deepcopy(dict(payload)) if payload is not None else None,
        "reason": reason,
    }


def projection_to_export_rows(envelope: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Flatten the already-built projection without recalculating it."""
    value = _mapping("envelope", envelope)
    required = {
        "contract",
        "schema_version",
        "resource",
        "method",
        "method_version",
        "as_of_ms",
        "state",
        "source",
        "payload",
        "reason",
    }
    if not required <= set(value):
        raise ValueError("projection envelope fields are incomplete")
    if value["contract"] != CONTRACT_ID or value["schema_version"] != SCHEMA_VERSION:
        raise ValueError("projection envelope identity is unsupported")
    validated = build_projection_envelope(
        resource=value["resource"],
        method=value["method"],
        method_version=value["method_version"],
        as_of_ms=value["as_of_ms"],
        state=value["state"],
        source=value["source"],
        payload=value["payload"],
        reason=value["reason"],
    )
    source = validated["source"]
    payload = validated["payload"]
    if payload is None:
        return [
            {
                "contract": CONTRACT_ID,
                "resource": value["resource"],
                "method": value["method"],
                "method_version": value["method_version"],
                "as_of_ms": value["as_of_ms"],
                "state": value["state"],
                "metric": "__projection__",
                "value": None,
                "metric_state": str(value["state"]).upper(),
                "source_generation": source.get("source_generation"),
                "journal_watermark": source.get("journal_watermark"),
                "source": deepcopy(source),
                "reason": validated["reason"],
            }
        ]
    metrics = _mapping(
        "envelope.payload.metrics", _mapping("payload", payload).get("metrics")
    )
    rows: list[dict[str, Any]] = []
    for metric_name in sorted(metrics):
        metric = _mapping(f"metric {metric_name}", metrics[metric_name])
        rows.append(
            {
                "contract": CONTRACT_ID,
                "resource": value["resource"],
                "method": value["method"],
                "method_version": value["method_version"],
                "as_of_ms": value["as_of_ms"],
                "state": value["state"],
                "metric": _required_text("metric name", metric_name),
                "value": metric.get("value"),
                "metric_state": _required_text("metric.state", metric.get("state")),
                "source_generation": source.get("source_generation"),
                "journal_watermark": source.get("journal_watermark"),
                "source": deepcopy(source),
                "reason": metric.get("reason"),
            }
        )
    return rows


def _receipt_identity(
    *,
    first_name: str,
    first: Any,
    second_name: str,
    second: Any,
    third_name: str,
    third: Any,
) -> tuple[str, str, str]:
    values = (
        _required_text(first_name, first),
        _required_text(second_name, second),
        _required_text(third_name, third),
    )
    if len(set(values)) != len(values):
        raise ValueError("receipt identity fields must be distinct")
    return values


def build_command_receipt(
    *,
    command_id: str,
    correlation_id: str,
    idempotency_key: str,
    command: str,
    state: str,
    outcome_type: str,
    outcome_known: bool,
    as_of_ms: int,
    reason: str | None,
) -> dict[str, Any]:
    """Build a truthful, identity-bound command receipt."""
    command_id, correlation_id, idempotency_key = _receipt_identity(
        first_name="command_id",
        first=command_id,
        second_name="correlation_id",
        second=correlation_id,
        third_name="idempotency_key",
        third=idempotency_key,
    )
    command = _required_text("command", command)
    state = _required_text("state", state)
    if state not in COMMAND_STATES:
        raise ValueError(f"unsupported command state: {state}")
    outcome_type = _required_text("outcome_type", outcome_type)
    expected_outcome = _COMMAND_OUTCOME_BY_STATE[state]
    if outcome_type != expected_outcome:
        raise ValueError("command state and outcome do not agree")
    if not isinstance(outcome_known, bool):
        raise ValueError("outcome_known must be boolean")
    if outcome_known is not (state != "uncertain"):
        raise ValueError("uncertain command outcome must remain unknown")
    as_of_ms = _timestamp("as_of_ms", as_of_ms)
    if reason is not None:
        reason = _required_text("reason", reason)
    if state in {"uncertain", "failed"} and reason is None:
        raise ValueError(f"{state} command requires a reason")
    if state in {"queued", "claimed", "dispatched", "verified"} and reason is not None:
        raise ValueError(f"{state} command cannot carry a failure reason")
    return {
        "contract": CONTRACT_ID,
        "receipt_type": "command",
        "command_id": command_id,
        "correlation_id": correlation_id,
        "idempotency_key": idempotency_key,
        "command": command,
        "state": state,
        "outcome": {"type": outcome_type, "known": outcome_known},
        "as_of_ms": as_of_ms,
        "reason": reason,
    }


def build_recovery_receipt(
    *,
    episode_id: str,
    operation_id: str,
    correlation_id: str,
    idempotency_key: str,
    outcome_type: str,
    outcome_known: bool,
    verification_state: str,
    as_of_ms: int,
    reason: str | None,
) -> dict[str, Any]:
    """Build an identity-bound recovery receipt with explicit uncertainty."""
    episode_id, operation_id, correlation_id = _receipt_identity(
        first_name="episode_id",
        first=episode_id,
        second_name="operation_id",
        second=operation_id,
        third_name="correlation_id",
        third=correlation_id,
    )
    idempotency_key = _required_text("idempotency_key", idempotency_key)
    if idempotency_key in {episode_id, operation_id, correlation_id}:
        raise ValueError("receipt identity fields must be distinct")
    outcome_type = _required_text("outcome_type", outcome_type)
    if outcome_type not in RECOVERY_OUTCOMES:
        raise ValueError(f"unsupported recovery outcome: {outcome_type}")
    verification_state = _required_text("verification_state", verification_state)
    if verification_state not in RECOVERY_VERIFICATION_STATES:
        raise ValueError(
            f"unsupported recovery verification state: {verification_state}"
        )
    if verification_state != _RECOVERY_VERIFICATION_BY_OUTCOME[outcome_type]:
        raise ValueError("recovery outcome and verification state do not agree")
    if not isinstance(outcome_known, bool):
        raise ValueError("outcome_known must be boolean")
    if outcome_known is not (outcome_type != "UNCERTAIN"):
        raise ValueError("uncertain recovery outcome must remain unknown")
    as_of_ms = _timestamp("as_of_ms", as_of_ms)
    if reason is not None:
        reason = _required_text("reason", reason)
    if outcome_type in {"UNCERTAIN", "FAILED"} and reason is None:
        raise ValueError(f"{outcome_type.lower()} recovery requires a reason")
    if outcome_type in {"RECONCILE_ONLY", "VERIFIED"} and reason is not None:
        raise ValueError(
            f"{outcome_type.lower()} recovery cannot carry a failure reason"
        )
    return {
        "contract": CONTRACT_ID,
        "receipt_type": "recovery",
        "episode_id": episode_id,
        "operation_id": operation_id,
        "correlation_id": correlation_id,
        "idempotency_key": idempotency_key,
        "outcome": {"type": outcome_type, "known": outcome_known},
        "verification": {"state": verification_state},
        "as_of_ms": as_of_ms,
        "reason": reason,
    }


__all__ = [
    "COMMAND_STATES",
    "CONTRACT_ID",
    "PROJECTION_STATES",
    "RECOVERY_OUTCOMES",
    "SCHEMA_VERSION",
    "build_command_receipt",
    "build_projection_envelope",
    "build_recovery_receipt",
    "projection_to_export_rows",
]
