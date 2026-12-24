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
import math
import re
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
    if type(value) is not str or not value.strip():
        raise ValueError(f"{name} must be non-empty text")
    return value


def _timestamp(name: str, value: Any, *, allow_none: bool = False) -> int | None:
    if value is None and allow_none:
        return None
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer timestamp")
    return value


def _mapping(name: str, value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be an object")
    return value


# Keep originals alive while iterating: a producer may yield temporary objects.
_EvidenceMemo = dict[int, tuple[Any, Any]]


def _wire_copy(value: Any, memo: _EvidenceMemo) -> Any:
    """Detach at first observation and reuse only completed snapshots."""
    if isinstance(value, Mapping) or type(value) is list:
        identity = id(value)
        if identity in memo:
            _, captured = memo[identity]
            if captured is None:
                raise ValueError("cyclic projection evidence")
            return captured
        memo[identity] = (value, None)
        if type(value) is list:
            result = [_wire_copy(item, memo) for item in value]
        else:
            result = {}
            for key, item in value.items():
                if type(key) is not str or key in result:
                    raise ValueError("projection keys must be distinct strings")
                if key.strip().lower() == "live_trades":
                    raise ValueError("live_trades is not authoritative")
                result[key] = _wire_copy(item, memo)
        memo[identity] = (value, result)
        return result
    if type(value) is str:
        if value.strip().lower() == "live_trades":
            raise ValueError("live_trades is not authoritative")
        return value
    if value is None or type(value) is int or type(value) is bool:
        return value
    if type(value) is float and math.isfinite(value):
        return value
    raise ValueError("projection must contain JSON data")


def _snapshot(name: str, value: Any, memo: _EvidenceMemo) -> dict[str, Any]:
    try:
        return _wire_copy(_mapping(name, value), memo)
    except RecursionError as exc:
        raise ValueError(f"{name} is cyclic or too deep") from exc


def _identity(name: str, value: Any) -> str:
    text = _required_text(name, value)
    if not text.isprintable() or text != text.strip():
        raise ValueError(f"invalid {name}")
    return text


def _read_only_source(source: Any, memo: _EvidenceMemo) -> dict[str, Any]:
    result = _snapshot("source", source, memo)
    _identity("source.kind", result.get("kind"))
    if result.get("read_only") is not True:
        raise ValueError("source.read_only must be true")
    return result


def _validate_metrics(payload: dict[str, Any]) -> None:
    metrics = _mapping("payload.metrics", payload.get("metrics"))
    if not metrics or "__projection__" in metrics:
        raise ValueError("fresh metrics must be nonempty and not use the projection sentinel")
    for name, item in metrics.items():
        _identity("metric name", name)
        metric = _mapping(f"metric {name}", item)
        if set(metric) - {"state", "value", "reason", "unit", "definition"}:
            raise ValueError("unsupported metric metadata")
        state = metric.get("state")
        if state == "KNOWN":
            value = metric.get("value")
            if not isinstance(value, str) or not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", value):
                raise ValueError("known metric requires fixed-point decimal text")
            if metric.get("reason") is not None:
                raise ValueError("known metric cannot carry a reason")
        elif state in ("UNKNOWN", "STALE"):
            if "value" not in metric or metric["value"] is not None:
                raise ValueError("unavailable metric requires explicit null")
            _required_text("metric.reason", metric.get("reason"))
            if payload.get("status") == "COMPLETE":
                raise ValueError("complete projection cannot contain unavailable metrics")
        else:
            raise ValueError("unsupported metric state")


def _check_source_cut(
    row: Mapping[str, Any], method: str, method_version: str, as_of_ms: int | None,
) -> None:
    if "as_of_ms" in row:
        observed = _timestamp("source.as_of_ms", row["as_of_ms"], allow_none=True)
        if observed != as_of_ms:
            raise ValueError("source timestamp mismatch")
    if (
        row.get("method", method) != method
        or row.get("method_version", method_version) != method_version
    ):
        raise ValueError("source method mismatch")


def _validate_cut(
    payload: dict[str, Any], source: dict[str, Any],
    method: str, method_version: str, as_of_ms: int | None,
) -> None:
    if as_of_ms is None:
        raise ValueError("fresh projection requires as_of_ms")

    for key in ("source_generation", "journal_watermark"):
        _identity(f"source.{key}", source.get(key))

    if {"source_generation", "journal_watermark", "method", "method_version"} & payload.keys():
        raise ValueError("duplicate projection metadata")
    pf5 = bool({"calculator", "reporting_currency", "status", "reasons"} & payload.keys())
    pf5 = pf5 or payload.get("contract") == "V4-PF5.2"
    if pf5:
        if payload.get("contract") != "V4-PF5.2" or payload.get("reporting_currency") != "USDT":
            raise ValueError("PF5.2 identity or reporting currency mismatch")
        if payload.get("status") not in ("COMPLETE", "INCOMPLETE", "STALE"):
            raise ValueError("invalid PF5.2 status")
        reasons = payload.get("reasons")
        if not isinstance(reasons, list) or (payload["status"] == "COMPLETE" and reasons):
            raise ValueError("invalid PF5.2 reasons")
        for reason in reasons:
            _required_text("payload reason", reason)
    if pf5 or "as_of_ms" in payload:
        if _timestamp("payload.as_of_ms", payload.get("as_of_ms")) != as_of_ms:
            raise ValueError("projection timestamp mismatch")
    if pf5:
        calculator = _mapping("calculator", payload.get("calculator"))
        if calculator.get("id") != method or calculator.get("version") != method_version:
            raise ValueError("projection calculator mismatch")
    if pf5 or "source" in payload:
        embedded = _mapping("payload.source", payload.get("source"))
        _check_source_cut(embedded, method, method_version, as_of_ms)
        if embedded.get("read_only") is not True or any(
            embedded.get(key) != source[key] for key in ("source_generation", "journal_watermark")
        ) or embedded.get("kind", source["kind"]) != source["kind"]:
            raise ValueError("projection source mismatch")
    _validate_metrics(payload)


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
    resource = _identity("resource", resource)
    method = _identity("method", method)
    method_version = _identity("method_version", method_version)
    state = _required_text("state", state)
    if state not in PROJECTION_STATES:
        raise ValueError(f"unsupported projection state: {state}")
    as_of_ms = _timestamp("as_of_ms", as_of_ms, allow_none=True)
    memo: _EvidenceMemo = {}
    source_copy = _read_only_source(source, memo)
    _check_source_cut(source_copy, method, method_version, as_of_ms)

    if reason is not None:
        reason = _required_text("reason", reason)
    if state == "fresh":
        if not isinstance(payload, Mapping):
            raise ValueError("fresh projection payload is required")
        payload = _snapshot("payload", payload, memo)
        _validate_cut(payload, source_copy, method, method_version, as_of_ms)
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
        "payload": payload,
        "reason": reason,
    }


def projection_to_export_rows(envelope: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Flatten the already-built projection without recalculating it."""
    # Read each supplied pair once. A set of keys can hide repeated fields.
    value = {}
    # A nested back-reference must not start a second envelope traversal.
    memo: _EvidenceMemo = {id(envelope): (envelope, None)}
    for key, item in _mapping("envelope", envelope).items():
        if type(key) is not str or key in value:
            raise ValueError("projection envelope requires distinct string fields")
        if key in ("source", "payload") and item is not None:
            item = _snapshot(key, item, memo)
        value[key] = item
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
    if required != set(value):
        raise ValueError("projection envelope fields do not match v1")
    if (
        _required_text("contract", value["contract"]) != CONTRACT_ID
        or _required_text("schema_version", value["schema_version"]) != SCHEMA_VERSION
    ):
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
                "resource": validated["resource"],
                "method": validated["method"],
                "method_version": validated["method_version"],
                "as_of_ms": validated["as_of_ms"],
                "state": validated["state"],
                "metric": "__projection__",
                "value": None,
                "metric_state": str(validated["state"]).upper(),
                "source_generation": source.get("source_generation"),
                "journal_watermark": source.get("journal_watermark"),
                "source": deepcopy(source),
                "reason": validated["reason"],
            }
        ]
    metrics = _mapping(
        "envelope.payload.metrics", _mapping("payload", payload).get("metrics")
    )
    # Report completeness is independent of envelope freshness and metric state.
    report = {}
    if payload.get("contract") == "V4-PF5.2":
        report = {"status": payload["status"], "reasons": payload["reasons"]}
    rows: list[dict[str, Any]] = []
    for metric_name in sorted(metrics):
        metric = _mapping(f"metric {metric_name}", metrics[metric_name])
        rows.append(
            {
                "contract": CONTRACT_ID,
                "resource": validated["resource"],
                "method": validated["method"],
                "method_version": validated["method_version"],
                "as_of_ms": validated["as_of_ms"],
                "state": validated["state"],
                "metric": _required_text("metric name", metric_name),
                "value": metric.get("value"),
                "metric_state": _required_text("metric.state", metric.get("state")),
                "source_generation": source.get("source_generation"),
                "journal_watermark": source.get("journal_watermark"),
                "source": deepcopy(source),
                "reason": metric.get("reason"),
                **deepcopy(report),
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
        _identity(first_name, first),
        _identity(second_name, second),
        _identity(third_name, third),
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
    command = _identity("command", command)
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
    idempotency_key = _identity("idempotency_key", idempotency_key)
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
