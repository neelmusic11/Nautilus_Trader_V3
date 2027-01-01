"""Native execution-event identity and journal contract for NT-V4 PF3.1.

This module is deliberately independent of PostgreSQL and Nautilus imports.  It
normalizes native order/position events into one immutable record, preserves
the native event UUID as the replay identity, and supplies the one PostgreSQL
writer used by the strategy bridge.  The destination is the existing generic
``events`` table with ``category='execution'``; accounting journal rows are a
different authority and are never written here.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Any


SCHEMA_VERSION = "nt-v4-execution-event/v1"
JOURNAL_CATEGORY = "execution"

ATTRIBUTION_OWNED = "OWNED"
ATTRIBUTION_EXTERNAL = "EXTERNAL_UNATTRIBUTED"
ATTRIBUTION_UNKNOWN = "UNKNOWN"
_ATTRIBUTION_STATES = frozenset(
    {ATTRIBUTION_OWNED, ATTRIBUTION_EXTERNAL, ATTRIBUTION_UNKNOWN}
)

PROTECTION_NONE = "NONE"
PROTECTION_MANAGED = "MANAGED"
PROTECTION_UNVERIFIED = "UNVERIFIED"
_PROTECTION_STATES = frozenset(
    {PROTECTION_NONE, PROTECTION_MANAGED, PROTECTION_UNVERIFIED}
)

_EVENT_TYPE_BY_CLASS = {
    "OrderInitialized": "ORDER_INITIALIZED",
    "OrderSubmitted": "ORDER_SUBMITTED",
    "OrderAccepted": "ORDER_ACCEPTED",
    "OrderRejected": "ORDER_REJECTED",
    "OrderDenied": "ORDER_DENIED",
    "OrderEmulated": "ORDER_EMULATED",
    "OrderReleased": "ORDER_RELEASED",
    "OrderCanceled": "ORDER_CANCELED",
    "OrderCancelRejected": "ORDER_CANCEL_REJECTED",
    "OrderExpired": "ORDER_EXPIRED",
    "OrderTriggered": "ORDER_TRIGGERED",
    "OrderPendingUpdate": "ORDER_PENDING_UPDATE",
    "OrderPendingCancel": "ORDER_PENDING_CANCEL",
    "OrderUpdated": "ORDER_UPDATED",
    "OrderModifyRejected": "ORDER_MODIFY_REJECTED",
    "OrderFilled": "ORDER_FILLED",
    "PositionOpened": "POSITION_OPENED",
    "PositionChanged": "POSITION_CHANGED",
    "PositionClosed": "POSITION_CLOSED",
    "PositionAdjusted": "POSITION_ADJUSTED",
}

ORDER_EVENT_TYPES = frozenset(
    value for key, value in _EVENT_TYPE_BY_CLASS.items() if key.startswith("Order")
) | {"ORDER_PARTIALLY_FILLED"}
POSITION_EVENT_TYPES = frozenset(
    value for key, value in _EVENT_TYPE_BY_CLASS.items() if key.startswith("Position")
)
EVENT_TYPES = ORDER_EVENT_TYPES | POSITION_EVENT_TYPES

_ORDER_EVENT_CLASSES = frozenset(
    key for key in _EVENT_TYPE_BY_CLASS if key.startswith("Order")
)
_POSITION_EVENT_CLASSES = frozenset(
    key for key in _EVENT_TYPE_BY_CLASS if key.startswith("Position")
)


class ExecutionEventConflict(RuntimeError):
    """Raised when one native event identity is replayed with different bytes."""


class ExecutionEventUnavailable(RuntimeError):
    """Raised when the journal connection is unavailable."""


def _text(value: Any) -> str | None:
    if value is None:
        return None
    named = getattr(value, "name", None)
    text = str(named if named is not None else value).strip()
    return text or None


def _required_text(value: Any, field_name: str) -> str:
    result = _text(value)
    if result is None:
        raise ValueError(f"{field_name} is required")
    return result


def _event_identity(value: Any, *, native: bool = False) -> str:
    if native and type(value).__name__ == "UUID4":
        try:
            from nautilus_trader.core.uuid import UUID4
        except ImportError as error:
            raise ValueError("unverifiable native_event_id") from error

        if type(value) is UUID4:
            value = str(value)
    if type(value) is not str or not value or value != value.strip() or not value.isprintable():
        raise ValueError("invalid native_event_id")
    return value


def _nonnegative_timestamp(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer")
    return value


def _canonicalize(value: Any) -> Any:
    if isinstance(value, Mapping):
        if any(type(key) is not str for key in value):
            raise TypeError("execution-event payload mapping keys must be strings")
        return {key: _canonicalize(value[key]) for key in sorted(value)}
    if isinstance(value, (list, tuple)):
        return [_canonicalize(item) for item in value]
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("execution-event payload Decimal must be finite")
        return format(value, "f")
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("execution-event payload float must be finite")
        return value
    if value is None or isinstance(value, (str, int, bool)):
        return value
    raise TypeError(
        f"unsupported execution-event payload value: {type(value).__name__}"
    )


def _freeze_payload(value: Any) -> Any:
    """Copy supported payload values into immutable containers."""
    if isinstance(value, Mapping):
        if any(type(key) is not str for key in value):
            raise TypeError("execution-event payload mapping keys must be strings")
        return MappingProxyType(
            {key: _freeze_payload(value[key]) for key in sorted(value)}
        )
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_payload(item) for item in value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("execution-event payload Decimal must be finite")
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("execution-event payload float must be finite")
        return value
    if value is None or isinstance(value, (str, int, bool)):
        return value
    raise TypeError(
        f"unsupported execution-event payload value: {type(value).__name__}"
    )


def _canonical_json(value: Any) -> str:
    return json.dumps(
        _canonicalize(value),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )


def _event_is_external(event: Any) -> bool:
    native_strategy = getattr(event, "strategy_id", None)
    checker = getattr(native_strategy, "is_external", None)
    return bool(checker()) if callable(checker) else False


def _order_is_closed(order: Any) -> bool | None:
    if order is None:
        return None
    value = getattr(order, "is_closed", None)
    return value if isinstance(value, bool) else None


def _order_has_leaves(order: Any) -> bool | None:
    if order is None:
        return None
    value = getattr(order, "leaves_qty", None)
    if value is None:
        return None
    try:
        return Decimal(str(value)) > 0
    except (InvalidOperation, TypeError, ValueError):
        return None


def event_type_for_native(event: Any, *, order: Any = None) -> str:
    """Map a native NT event class to the stable PF3.1 event vocabulary."""
    class_name = type(event).__name__
    try:
        event_type = _EVENT_TYPE_BY_CLASS[class_name]
    except KeyError as exc:
        raise ValueError(f"unsupported native execution event: {class_name}") from exc
    if class_name == "OrderFilled":
        order_closed = _order_is_closed(order)
        order_has_leaves = _order_has_leaves(order)
        if order_closed is None and order_has_leaves is None:
            raise ValueError(
                "OrderFilled requires native order state to classify fill state"
            )
        if order_closed is False or order_has_leaves is True:
            return "ORDER_PARTIALLY_FILLED"
    return event_type


def protection_state_from_order(order: Any) -> str:
    """Classify protection only from native order state and explicit tags."""
    if order is None:
        return PROTECTION_UNVERIFIED
    missing = object()
    native = getattr(order, "is_reduce_only", missing)
    legacy = getattr(order, "reduce_only", missing)
    for flag in (native, legacy):
        if flag is not missing and not isinstance(flag, bool):
            return PROTECTION_UNVERIFIED
    if native is not missing and legacy is not missing and native is not legacy:
        return PROTECTION_UNVERIFIED
    tags = {
        str(tag).strip().lower()
        for tag in (getattr(order, "tags", None) or [])
        if str(tag).strip()
    }
    if {"safety", "hard_floor"}.intersection(tags):
        return PROTECTION_MANAGED
    if native is True or legacy is True:
        return PROTECTION_MANAGED
    return PROTECTION_NONE


@dataclass(frozen=True)
class ExecutionEvent:
    """One immutable, replayable native execution or position event."""

    native_event_id: str
    event_type: str
    aggregate_type: str
    strategy_id: str | None
    attribution_state: str
    account_id: str | None
    instrument_id: str | None
    client_order_id: str | None
    venue_order_id: str | None
    position_id: str | None
    position_side: str | None
    protection_state: str
    ts_event_ns: int
    ts_init_ns: int
    reconciliation: bool
    payload: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "native_event_id",
            _event_identity(self.native_event_id),
        )
        event_type = _required_text(self.event_type, "event_type").upper()
        if event_type not in EVENT_TYPES:
            raise ValueError(f"unsupported execution event type: {event_type}")
        object.__setattr__(self, "event_type", event_type)
        aggregate_type = _required_text(self.aggregate_type, "aggregate_type").upper()
        if aggregate_type not in {"ORDER", "POSITION"}:
            raise ValueError("aggregate_type must be ORDER or POSITION")
        object.__setattr__(self, "aggregate_type", aggregate_type)
        valid_event_types = (
            ORDER_EVENT_TYPES if aggregate_type == "ORDER" else POSITION_EVENT_TYPES
        )
        if event_type not in valid_event_types:
            raise ValueError(
                f"event_type {event_type} is incompatible with aggregate_type "
                f"{aggregate_type}"
            )
        attribution = _required_text(
            self.attribution_state, "attribution_state"
        ).upper()
        if attribution not in _ATTRIBUTION_STATES:
            raise ValueError(f"unsupported attribution state: {attribution}")
        object.__setattr__(self, "attribution_state", attribution)
        strategy_id = _text(self.strategy_id)
        if attribution == ATTRIBUTION_OWNED and strategy_id is None:
            raise ValueError("owned execution events require strategy_id")
        if attribution != ATTRIBUTION_OWNED and strategy_id is not None:
            raise ValueError("unowned execution events must not carry strategy_id")
        object.__setattr__(self, "strategy_id", strategy_id)
        protection = _required_text(self.protection_state, "protection_state").upper()
        if protection not in _PROTECTION_STATES:
            raise ValueError(f"unsupported protection state: {protection}")
        object.__setattr__(self, "protection_state", protection)
        object.__setattr__(self, "account_id", _text(self.account_id))
        object.__setattr__(self, "instrument_id", _text(self.instrument_id))
        object.__setattr__(self, "client_order_id", _text(self.client_order_id))
        object.__setattr__(self, "venue_order_id", _text(self.venue_order_id))
        object.__setattr__(self, "position_id", _text(self.position_id))
        object.__setattr__(self, "position_side", _text(self.position_side))
        object.__setattr__(
            self, "ts_event_ns", _nonnegative_timestamp(self.ts_event_ns, "ts_event_ns")
        )
        object.__setattr__(
            self, "ts_init_ns", _nonnegative_timestamp(self.ts_init_ns, "ts_init_ns")
        )
        if not isinstance(self.reconciliation, bool):
            raise ValueError("reconciliation must be boolean")
        if not isinstance(self.payload, Mapping):
            raise ValueError("payload must be an object")
        payload = _freeze_payload(self.payload)
        if not _RESERVED_FIELDS.isdisjoint(payload):
            raise ValueError("reserved execution-event payload field")
        object.__setattr__(self, "payload", payload)

    @classmethod
    def from_mapping(cls, record: Mapping[str, Any]) -> "ExecutionEvent":
        if not isinstance(record, Mapping):
            raise TypeError("execution event record must be an object")
        record = dict(record)
        if any(type(key) is not str for key in record):
            raise TypeError("execution-event record keys must be plain strings")
        version = record.pop("schema_version", SCHEMA_VERSION)
        if type(version) is not str or version != SCHEMA_VERSION:
            raise ValueError("unsupported execution-event schema_version")
        if record.keys() != _RECORD_FIELDS:
            raise ValueError("execution-event record fields do not match v1")
        # Replay already carries serialized fields. Do not pass native-like
        # objects or padded aliases through the adapter's text coercion.
        for key in ("ts_event_ns", "ts_init_ns"):
            if type(record[key]) is not int:
                raise ValueError(f"invalid replay timestamp: {key}")
        for key in (
            "strategy_id", "account_id", "instrument_id", "client_order_id",
            "venue_order_id", "position_id", "position_side",
        ):
            value = record[key]
            if value is not None and (
                type(value) is not str or not value or value != value.strip() or not value.isprintable()
            ):
                raise ValueError(f"invalid replay identity: {key}")
        for key in ("event_type", "aggregate_type", "attribution_state", "protection_state"):
            value = record[key]
            if type(value) is not str or value != value.strip().upper():
                raise ValueError(f"noncanonical replay token: {key}")
        return cls(**record)

    @property
    def schema_version(self) -> str:
        return SCHEMA_VERSION

    def canonical_record(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "native_event_id": self.native_event_id,
            "event_type": self.event_type,
            "aggregate_type": self.aggregate_type,
            "strategy_id": self.strategy_id,
            "attribution_state": self.attribution_state,
            "account_id": self.account_id,
            "instrument_id": self.instrument_id,
            "client_order_id": self.client_order_id,
            "venue_order_id": self.venue_order_id,
            "position_id": self.position_id,
            "position_side": self.position_side,
            "protection_state": self.protection_state,
            "ts_event_ns": self.ts_event_ns,
            "ts_init_ns": self.ts_init_ns,
            "reconciliation": self.reconciliation,
            "payload": self.payload,
        }

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(
            _canonical_json(self.canonical_record()).encode("utf-8")
        ).hexdigest()

    def journal_payload(self) -> dict[str, Any]:
        payload = _canonicalize(self.payload)
        if not isinstance(payload, dict):
            raise ValueError("execution-event payload must remain an object")
        payload.update(
            {
                "schema_version": self.schema_version,
                "native_event_id": self.native_event_id,
                "aggregate_type": self.aggregate_type,
                "attribution_state": self.attribution_state,
                "account_id": self.account_id,
                "client_order_id": self.client_order_id,
                "venue_order_id": self.venue_order_id,
                "position_id": self.position_id,
                "position_side": self.position_side,
                "protection_state": self.protection_state,
                "ts_event_ns": self.ts_event_ns,
                "ts_init_ns": self.ts_init_ns,
                "reconciliation": self.reconciliation,
                "fingerprint": self.fingerprint,
            }
        )
        return payload


_RECORD_FIELDS = frozenset(item.name for item in fields(ExecutionEvent))
_RESERVED_FIELDS = _RECORD_FIELDS | {"schema_version", "fingerprint"}


def _trade_reference(value: Any, field: str) -> str:
    if type(value) is not str:
        # Do not import native dependencies in the text-only projection path.
        if type(value).__name__ != "TradeId":
            raise ValueError(f"unsupported {field}")
        from nautilus_trader.model.identifiers import TradeId

        if type(value) is not TradeId:
            raise ValueError(f"unsupported {field}")
        value = str(value)
    if not value or value != value.strip() or not value.isprintable():
        raise ValueError(f"invalid {field}")
    return value


def from_native_event(
    event: Any,
    *,
    strategy_id: str | None,
    order: Any = None,
    external: bool = False,
    reconciliation: bool | None = None,
    protection_state: str | None = None,
) -> ExecutionEvent:
    """Build a record from a native NT event without replacing its identity."""
    class_name = type(event).__name__
    if class_name not in _ORDER_EVENT_CLASSES | _POSITION_EVENT_CLASSES:
        raise ValueError(f"unsupported native execution event: {class_name}")
    native_strategy = getattr(event, "strategy_id", None)
    is_external = external or _event_is_external(event)
    attribution = (
        ATTRIBUTION_EXTERNAL
        if is_external
        else ATTRIBUTION_OWNED
        if _text(strategy_id)
        else ATTRIBUTION_UNKNOWN
    )
    effective_strategy = (
        None if attribution != ATTRIBUTION_OWNED else _text(strategy_id)
    )
    aggregate_type = "ORDER" if class_name in _ORDER_EVENT_CLASSES else "POSITION"
    event_type = event_type_for_native(event, order=order)
    native_event_id = _event_identity(getattr(event, "id", None), native=True)
    event_strategy_id = _text(native_strategy)
    client_order_id = _text(getattr(event, "client_order_id", None))
    if client_order_id is None:
        client_order_id = _text(getattr(event, "closing_order_id", None)) or _text(
            getattr(event, "opening_order_id", None)
        )
    position_side = _text(getattr(event, "position_side", None))
    if position_side is None and aggregate_type == "POSITION":
        position_side = _text(getattr(event, "side", None))
    event_reconciliation = (
        bool(reconciliation)
        if reconciliation is not None
        else bool(getattr(event, "reconciliation", False))
    )
    payload: dict[str, Any] = {
        "event_class": class_name,
        "native_strategy_id": event_strategy_id,
        "event_state": event_type.removeprefix("ORDER_").removeprefix("POSITION_"),
    }
    for field_name in (
        "reason",
        "quantity",
        "last_qty",
        "last_px",
        "venue_trade_id",
        "venue_fill_id",
    ):
        value = getattr(event, field_name, None)
        if value is not None:
            if field_name in ("venue_trade_id", "venue_fill_id"):
                payload[field_name] = _trade_reference(value, field_name)
            else:
                payload[field_name] = _text(value) if field_name == "reason" else str(value)
    if class_name == "OrderFilled":
        trade_id = getattr(event, "trade_id", None)
        if trade_id is not None:
            native_trade_id = _trade_reference(trade_id, "trade_id")
            if payload.get("venue_trade_id", native_trade_id) != native_trade_id:
                raise ValueError("conflicting trade_id and venue_trade_id")
            payload["venue_trade_id"] = native_trade_id
    if order is not None:
        leaves_qty = getattr(order, "leaves_qty", None)
        if leaves_qty is not None:
            payload["leaves_qty"] = str(leaves_qty)
        tags = getattr(order, "tags", None)
        if tags:
            payload["tags"] = [str(tag) for tag in tags]
    observed_protection = protection_state_from_order(order)
    if protection_state is not None:
        claimed = _required_text(protection_state, "protection_state").upper()
        if claimed not in _PROTECTION_STATES:
            raise ValueError(f"unsupported protection state: {claimed}")
        if claimed != observed_protection:
            observed_protection = PROTECTION_UNVERIFIED
    return ExecutionEvent(
        native_event_id=native_event_id,
        event_type=event_type,
        aggregate_type=aggregate_type,
        strategy_id=effective_strategy,
        attribution_state=attribution,
        account_id=_text(getattr(event, "account_id", None)),
        instrument_id=_text(getattr(event, "instrument_id", None)),
        client_order_id=client_order_id,
        venue_order_id=_text(getattr(event, "venue_order_id", None)),
        position_id=_text(getattr(event, "position_id", None)),
        position_side=position_side,
        protection_state=observed_protection,
        ts_event_ns=_nonnegative_timestamp(
            getattr(event, "ts_event", None), "ts_event"
        ),
        ts_init_ns=_nonnegative_timestamp(getattr(event, "ts_init", None), "ts_init"),
        reconciliation=event_reconciliation,
        payload=payload,
    )


def write_execution_event(connection: Any, event: ExecutionEvent) -> str:
    """Append one event, returning ``inserted`` or idempotent ``duplicate``.

    All writers serialize on the native event identity.  A matching replay is
    harmless; a different payload for the same identity is a hard conflict.
    """
    if connection is None or getattr(connection, "closed", False):
        raise ExecutionEventUnavailable(
            "execution-event journal connection is unavailable"
        )
    payload_json = _canonical_json(event.journal_payload())
    lock_key = f"nt-v4-execution-event:{event.native_event_id}"
    # The bridge holds its per-connection RLock only inside this cursor.
    # psycopg2 reports TRANSACTION_STATUS_IDLE as integer zero. Never commit
    # another caller's work, or toggle autocommit on the shared connection.
    with connection.cursor() as cursor:
        auto = getattr(connection, "autocommit", None)
        status_reader = getattr(connection, "get_transaction_status", None)

        def require_status(expected: int) -> None:
            status = status_reader() if callable(status_reader) else None
            if type(status) is not int or status != expected:
                raise ExecutionEventUnavailable("journal transaction state unconfirmed")

        if type(auto) is not bool:
            raise ExecutionEventUnavailable("unknown journal transaction mode")
        idle, in_transaction = 0, 2  # psycopg2 TRANSACTION_STATUS_IDLE / INTRANS
        require_status(idle)
        try:
            # Use a fresh snapshot for the lookup after waiting on the lock.
            cursor.execute(
                "BEGIN ISOLATION LEVEL READ COMMITTED"
                if auto else "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"
            )
            require_status(in_transaction)
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (lock_key,),
            )
            require_status(in_transaction)
            cursor.execute(
                """
                SELECT id, payload->>'fingerprint' AS fingerprint
                  FROM events
                 WHERE category=%s
                   AND payload->>'native_event_id'=%s
                 ORDER BY id
                 LIMIT 2
                """,
                (JOURNAL_CATEGORY, event.native_event_id),
            )
            require_status(in_transaction)
            existing = cursor.fetchone()
            if existing is not None:
                existing_fingerprint = (
                    existing["fingerprint"]
                    if isinstance(existing, Mapping)
                    else existing[1]
                )
                if (
                    existing_fingerprint != event.fingerprint
                    or cursor.fetchone() is not None
                ):
                    raise ExecutionEventConflict(
                        f"native event identity conflict: {event.native_event_id}"
                    )
                require_status(in_transaction)
            else:
                require_status(in_transaction)
                cursor.execute(
                    """
                    INSERT INTO events (category, type, strategy_id, instrument_id, payload)
                    VALUES (%s, %s, %s, %s, %s::jsonb)
                    """,
                    (
                        JOURNAL_CATEGORY,
                        event.event_type,
                        event.strategy_id,
                        event.instrument_id,
                        payload_json,
                    ),
                )
                if type(cursor.rowcount) is not int or cursor.rowcount != 1:
                    raise ExecutionEventUnavailable("journal insert was not confirmed")
                require_status(in_transaction)
            if auto:
                cursor.execute("COMMIT")
                if cursor.statusmessage != "COMMIT":
                    raise ExecutionEventUnavailable("journal commit was not confirmed")
            else:
                connection.commit()
            require_status(idle)
        except BaseException:
            try:
                if auto:
                    cursor.execute("ROLLBACK")
                else:
                    connection.rollback()
                require_status(idle)
            except Exception:
                # Keep a poisoned transaction out of the next bridge callback.
                # Surface the original failure; never retry an uncertain write.
                try:
                    connection.close()
                except Exception:
                    pass
            raise
        return "duplicate" if existing is not None else "inserted"
