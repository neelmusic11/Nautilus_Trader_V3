# -------------------------------------------------------------------------------------------------
#  Copyright (C) 2015-2026 Nautech Systems Pty Ltd. All rights reserved.
#  https://nautechsystems.io
#
#  Licensed under the GNU Lesser General Public License Version 3.0 (the "License");
#  You may not use this file except in compliance with the License.
#  You may obtain a copy of the License at https://www.gnu.org/licenses/lgpl-3.0.en.html
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.
# -------------------------------------------------------------------------------------------------

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any

import pandas as pd

from nautilus_trader.core import nautilus_pyo3
from nautilus_trader.core.correctness import PyCondition
from nautilus_trader.core.message import Document
from nautilus_trader.core.uuid import UUID4
from nautilus_trader.model.enums import ContingencyType
from nautilus_trader.model.enums import LiquiditySide
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.enums import OrderStatus
from nautilus_trader.model.enums import OrderType
from nautilus_trader.model.enums import PositionSide
from nautilus_trader.model.enums import TimeInForce
from nautilus_trader.model.enums import TrailingOffsetType
from nautilus_trader.model.enums import TriggerType
from nautilus_trader.model.enums import contingency_type_to_str
from nautilus_trader.model.enums import liquidity_side_to_str
from nautilus_trader.model.enums import order_side_to_str
from nautilus_trader.model.enums import order_status_to_str
from nautilus_trader.model.enums import order_type_to_str
from nautilus_trader.model.enums import position_side_to_str
from nautilus_trader.model.enums import time_in_force_to_str
from nautilus_trader.model.enums import trailing_offset_type_to_str
from nautilus_trader.model.enums import trigger_type_to_str
from nautilus_trader.model.functions import contingency_type_from_pyo3
from nautilus_trader.model.functions import contingency_type_to_pyo3
from nautilus_trader.model.functions import liquidity_side_from_pyo3
from nautilus_trader.model.functions import order_side_from_pyo3
from nautilus_trader.model.functions import order_side_to_pyo3
from nautilus_trader.model.functions import order_status_from_pyo3
from nautilus_trader.model.functions import order_status_to_pyo3
from nautilus_trader.model.functions import order_type_from_pyo3
from nautilus_trader.model.functions import order_type_to_pyo3
from nautilus_trader.model.functions import position_side_from_pyo3
from nautilus_trader.model.functions import time_in_force_from_pyo3
from nautilus_trader.model.functions import time_in_force_to_pyo3
from nautilus_trader.model.functions import trailing_offset_type_to_pyo3
from nautilus_trader.model.functions import trigger_type_to_pyo3
from nautilus_trader.model.identifiers import AccountId
from nautilus_trader.model.identifiers import ClientId
from nautilus_trader.model.identifiers import ClientOrderId
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.identifiers import OrderListId
from nautilus_trader.model.identifiers import PositionId
from nautilus_trader.model.identifiers import TradeId
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.identifiers import VenueOrderId
from nautilus_trader.model.objects import Money
from nautilus_trader.model.objects import Price
from nautilus_trader.model.objects import Quantity
from nautilus_trader.model.orders import Order


class PositionReadinessHealth(str, Enum):
    """Health of the core-owned position-readiness retrieval."""

    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    UNSUPPORTED_MODE = "UNSUPPORTED_MODE"


class PositionReadinessOutcome(str, Enum):
    """Terminal outcome for a position-readiness request."""

    COMPLETE = "COMPLETE"
    COMPLETE_EMPTY = "COMPLETE_EMPTY"
    FAILED = "FAILED"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"
    LATE_RESPONSE = "LATE_RESPONSE"


class PositionReportProvenance(str, Enum):
    """The origin of a position report supplied in a readiness response."""

    NATIVE = "NATIVE"
    DERIVED = "DERIVED"
    SYNTHETIC = "SYNTHETIC"


@dataclass(frozen=True)
class PositionReadinessRequest:
    """Versioned, account-pinned request for one instrument's raw venue state."""

    client_id: ClientId
    account_id: AccountId
    instrument_id: InstrumentId
    request_id: str
    generation: int
    contract_version: int = 1

    def __post_init__(self) -> None:
        if type(self.contract_version) is not int or self.contract_version != 1:
            raise ValueError(
                f"Unsupported position-readiness contract version: {self.contract_version}",
            )
        if type(self.request_id) is not str or not self.request_id:
            raise ValueError("request_id must be an exact non-empty string")
        if (
            not isinstance(self.generation, int)
            or isinstance(self.generation, bool)
            or self.generation < 1
        ):
            raise ValueError("generation must be a positive integer")

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": type(self).__name__,
            "contract_version": self.contract_version,
            "client_id": self.client_id.value,
            "account_id": self.account_id.value,
            "instrument_id": self.instrument_id.value,
            "request_id": self.request_id,
            "generation": self.generation,
        }

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> PositionReadinessRequest:
        return cls(
            client_id=ClientId(values["client_id"]),
            account_id=AccountId(values["account_id"]),
            instrument_id=InstrumentId.from_str(values["instrument_id"]),
            request_id=values["request_id"],
            generation=values["generation"],
            contract_version=values.get("contract_version", 0),
        )


@dataclass(frozen=True)
class PositionReadinessEnvelope:
    """
    The only terminal response identity-repair consumers may trust.

    An empty completion means only that the venue transport completed with zero
    raw reports. It never represents venue FLAT and is never identity proof.
    """

    request: PositionReadinessRequest
    outcome: PositionReadinessOutcome
    health: PositionReadinessHealth
    position_mode: str
    mode_source_timestamp_ns: int | None
    mode_source_generation: int | None
    completed_at_ns: int
    raw_reports: tuple[PositionStatusReport, ...] = ()
    report_provenance: tuple[PositionReportProvenance, ...] = ()
    detail: str | None = None
    contract_version: int = 1

    def __post_init__(self) -> None:
        if type(self.contract_version) is not int or self.contract_version != 1:
            raise ValueError(
                f"Unsupported position-readiness contract version: {self.contract_version}",
            )
        if len(self.raw_reports) != len(self.report_provenance):
            raise ValueError("Each raw report requires explicit provenance")
        if self.outcome is PositionReadinessOutcome.COMPLETE and not self.raw_reports:
            raise ValueError("COMPLETE requires at least one raw report")
        if self.outcome is PositionReadinessOutcome.COMPLETE_EMPTY and self.raw_reports:
            raise ValueError("COMPLETE_EMPTY must not contain reports")
        if self.health is PositionReadinessHealth.HEALTHY:
            metadata_error = self._position_mode_metadata_error()
            if metadata_error is not None:
                raise ValueError(metadata_error)
        for report in self.raw_reports:
            if report.account_id != self.request.account_id:
                raise ValueError("Readiness report account did not match request")
            if report.instrument_id != self.request.instrument_id:
                raise ValueError("Readiness report instrument did not match request")

    @classmethod
    def complete_empty(
        cls,
        *,
        request: PositionReadinessRequest,
        position_mode: str,
        mode_source_timestamp_ns: int | None,
        mode_source_generation: int | None,
        completed_at_ns: int,
    ) -> PositionReadinessEnvelope:
        return cls(
            request=request,
            outcome=PositionReadinessOutcome.COMPLETE_EMPTY,
            health=PositionReadinessHealth.HEALTHY,
            position_mode=position_mode,
            mode_source_timestamp_ns=mode_source_timestamp_ns,
            mode_source_generation=mode_source_generation,
            completed_at_ns=completed_at_ns,
        )

    @property
    def is_native_identity_proof(self) -> bool:
        """Return whether this can prove a non-flat native venue position."""
        try:
            return self._is_native_identity_proof()
        except Exception:
            return False

    def _is_native_identity_proof(self) -> bool:
        """Evaluate native proof under the public property's totality boundary."""
        return (
            self.outcome is PositionReadinessOutcome.COMPLETE
            and self.health is PositionReadinessHealth.HEALTHY
            and self._has_verified_position_mode
            and bool(self.raw_reports)
            and len(self.raw_reports) == len(self.report_provenance)
            and all(
                value is PositionReportProvenance.NATIVE
                for value in self.report_provenance
            )
            and self._has_native_identity_reports()
        )

    def _has_native_identity_reports(self) -> bool:
        """Return whether all raw reports carry distinct native position identity."""
        reported_position_ids: set[PositionId] = set()
        try:
            for report in self.raw_reports:
                if not self._is_native_identity_report(report):
                    return False
                if report.venue_position_id in reported_position_ids:
                    return False
                reported_position_ids.add(report.venue_position_id)
        except Exception:
            return False

        return True

    def _is_native_identity_report(self, report: object) -> bool:
        """Return whether one exact report carries valid native identity."""
        return (
            type(report) is PositionStatusReport
            and type(report.account_id) is AccountId
            and type(report.instrument_id) is InstrumentId
            and type(report.position_side) is PositionSide
            and type(report.quantity) is Quantity
            and type(report.venue_position_id) is PositionId
            and report.account_id == self.request.account_id
            and report.instrument_id == self.request.instrument_id
            and (
                report.position_side is PositionSide.LONG
                or report.position_side is PositionSide.SHORT
            )
            and report.quantity.as_decimal() > Decimal(0)
        )

    @property
    def _has_verified_position_mode(self) -> bool:
        return self._position_mode_metadata_error() is None

    def _position_mode_metadata_error(self) -> str | None:
        if (
            not isinstance(self.position_mode, str)
            or not self.position_mode.strip()
            or self.position_mode.strip().upper() == "UNKNOWN"
        ):
            return "HEALTHY readiness requires a verified position mode"
        if (
            not self._is_nonnegative_timestamp(self.mode_source_timestamp_ns)
            or not self._is_nonnegative_timestamp(self.completed_at_ns)
            or self.mode_source_timestamp_ns > self.completed_at_ns
        ):
            return "HEALTHY readiness requires a valid mode source timestamp"
        if (
            not isinstance(self.mode_source_generation, int)
            or isinstance(self.mode_source_generation, bool)
            or self.mode_source_generation < 1
        ):
            return "HEALTHY readiness requires a positive mode source generation"
        return None

    @staticmethod
    def _is_nonnegative_timestamp(value: object) -> bool:
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": type(self).__name__,
            "contract_version": self.contract_version,
            "request": self.request.to_dict(),
            "outcome": self.outcome.value,
            "health": self.health.value,
            "position_mode": self.position_mode,
            "mode_source_timestamp_ns": self.mode_source_timestamp_ns,
            "mode_source_generation": self.mode_source_generation,
            "completed_at_ns": self.completed_at_ns,
            "raw_reports": [report.to_dict() for report in self.raw_reports],
            "report_provenance": [value.value for value in self.report_provenance],
            "detail": self.detail,
        }

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> PositionReadinessEnvelope:
        return cls(
            request=PositionReadinessRequest.from_dict(values["request"]),
            outcome=PositionReadinessOutcome(values["outcome"]),
            health=PositionReadinessHealth(values["health"]),
            position_mode=values["position_mode"],
            mode_source_timestamp_ns=values.get("mode_source_timestamp_ns"),
            mode_source_generation=values.get("mode_source_generation"),
            completed_at_ns=values["completed_at_ns"],
            raw_reports=tuple(PositionStatusReport.from_dict(value) for value in values["raw_reports"]),
            report_provenance=tuple(
                PositionReportProvenance(value) for value in values["report_provenance"]
            ),
            detail=values.get("detail"),
            contract_version=values.get("contract_version", 0),
        )


class ExecutionReport(Document):
    """
    The base class for all execution reports.
    """

    def __init__(
        self,
        account_id: AccountId,
        instrument_id: InstrumentId,
        report_id: UUID4,
        ts_init: int,
    ) -> None:
        super().__init__(
            report_id,
            ts_init,
        )
        self.account_id = account_id
        self.instrument_id = instrument_id


class OrderStatusReport(ExecutionReport):
    """
    Represents an order status at a point in time.

    Reporting is best-effort; if filled exceeds quantity due to venue anomalies,
    avoid negative leaves_qty by clamping to zero.

    Parameters
    ----------
    account_id : AccountId
        The account ID for the report.
    instrument_id : InstrumentId
        The instrument ID for the report.
    venue_order_id : VenueOrderId
        The reported order ID (assigned by the venue).
    order_side : OrderSide {``BUY``, ``SELL``}
        The reported order side.
    order_type : OrderType
        The reported order type.
    time_in_force : TimeInForce {``GTC``, ``IOC``, ``FOK``, ``GTD``, ``DAY``, ``AT_THE_OPEN``, ``AT_THE_CLOSE``}
        The reported order time in force.
    order_status : OrderStatus
        The reported order status at the exchange.
    quantity : Quantity
        The reported order original quantity.
    filled_qty : Quantity
        The reported filled quantity at the exchange.
    report_id : UUID4
        The report ID.
    ts_accepted : int
        UNIX timestamp (nanoseconds) when the reported order was accepted.
    ts_last : int
        UNIX timestamp (nanoseconds) of the last order status change.
    ts_init : int
        UNIX timestamp (nanoseconds) when the object was initialized.
    client_order_id : ClientOrderId, optional
        The reported client order ID.
    order_list_id : OrderListId, optional
        The reported order list ID associated with the order.
    venue_position_id : PositionId, optional
        The reported venue position ID for the order. If the trading venue has
        associated a position ID / ticket with the order then pass that here,
        otherwise pass ``None`` and the execution engine OMS will handle
        position ID resolution.
    contingency_type : ContingencyType, default ``NO_CONTINGENCY``
        The reported order contingency type.
    expire_time : datetime, optional
        The order expiration.
    price : Price, optional
        The reported order price (LIMIT).
    trigger_price : Price, optional
        The reported order trigger price (STOP).
    trigger_type : TriggerType, default ``NO_TRIGGER``
        The reported order trigger type.
    limit_offset : Decimal, optional
        The trailing offset for the order price (LIMIT).
    trailing_offset : Decimal, optional
        The trailing offset for the trigger price (STOP).
    trailing_offset_type : TrailingOffsetType, default ``NO_TRAILING_OFFSET``
        The order trailing offset type.
    avg_px : Decimal, optional
        The reported order average fill price.
    display_qty : Quantity, optional
        The reported order quantity displayed on the public book (iceberg).
    post_only : bool, default False
        If the reported order will only provide liquidity (make a market).
    reduce_only : bool, default False
        If the reported order carries the 'reduce-only' execution instruction.
    cancel_reason : str, optional
        The reported reason for order cancellation.
    ts_triggered : int, optional
        UNIX timestamp (nanoseconds) when the object was initialized.

    Raises
    ------
    ValueError
        If `quantity` is not positive (> 0).
    ValueError
        If `filled_qty` is negative (< 0).
    ValueError
        If `trigger_price` is not ``None`` and `trigger_price` is equal to ``NO_TRIGGER``.
    ValueError
        If `limit_offset` or `trailing_offset` is not ``None`` and trailing_offset_type is equal to ``NO_TRAILING_OFFSET``.

    """

    def __init__(
        self,
        account_id: AccountId,
        instrument_id: InstrumentId,
        venue_order_id: VenueOrderId,
        order_side: OrderSide,
        order_type: OrderType,
        time_in_force: TimeInForce,
        order_status: OrderStatus,
        quantity: Quantity,
        filled_qty: Quantity,
        report_id: UUID4,
        ts_accepted: int,
        ts_last: int,
        ts_init: int,
        client_order_id: ClientOrderId | None = None,  # (None if external order)
        order_list_id: OrderListId | None = None,
        venue_position_id: PositionId | None = None,  # (None if not assigned by venue)
        linked_order_ids: list[ClientOrderId] | None = None,
        parent_order_id: ClientOrderId | None = None,
        contingency_type: ContingencyType = ContingencyType.NO_CONTINGENCY,
        expire_time: datetime | None = None,
        price: Price | None = None,
        trigger_price: Price | None = None,
        trigger_type: TriggerType = TriggerType.NO_TRIGGER,
        limit_offset: Decimal | None = None,
        trailing_offset: Decimal | None = None,
        trailing_offset_type: TrailingOffsetType | None = None,
        avg_px: Decimal | None = None,
        display_qty: Quantity | None = None,
        post_only: bool = False,
        reduce_only: bool = False,
        cancel_reason: str | None = None,
        ts_triggered: int | None = None,
    ) -> None:
        PyCondition.positive(quantity, "quantity")
        PyCondition.not_negative(filled_qty, "filled_qty")
        if trigger_price is not None and trigger_price > 0:
            PyCondition.not_equal(trigger_type, TriggerType.NO_TRIGGER, "trigger_type", "NONE")
        if limit_offset is not None or trailing_offset is not None:
            PyCondition.not_none(trailing_offset_type, "trailing_offset_type")
            PyCondition.not_equal(
                trailing_offset_type,
                TrailingOffsetType.NO_TRAILING_OFFSET,
                "trailing_offset_type",
                "NO_TRAILING_OFFSET",
            )

        super().__init__(
            account_id,
            instrument_id,
            report_id,
            ts_init,
        )
        self.client_order_id = client_order_id
        self.order_list_id = order_list_id
        self.venue_order_id = venue_order_id
        self.venue_position_id = venue_position_id
        self.linked_order_ids = linked_order_ids
        self.parent_order_id = parent_order_id
        self.order_side = order_side
        self.order_type = order_type
        self.contingency_type = contingency_type
        self.time_in_force = time_in_force
        self.expire_time = expire_time
        self.order_status = order_status
        self.price = price
        self.trigger_price = trigger_price
        self.trigger_type = trigger_type
        self.limit_offset = limit_offset
        self.trailing_offset = trailing_offset
        self.trailing_offset_type = trailing_offset_type
        self.quantity = quantity
        self.filled_qty = filled_qty

        # Clamp to minimum zero for robustness
        self.leaves_qty = self.quantity.saturating_sub(self.filled_qty)

        self.display_qty = display_qty
        self.avg_px = avg_px
        self.post_only = post_only
        self.reduce_only = reduce_only
        self.cancel_reason = cancel_reason
        self.ts_accepted = ts_accepted
        self.ts_triggered = ts_triggered or 0
        self.ts_last = ts_last

    @property
    def is_open(self) -> bool:
        """
        Return whether the reported order status is 'open'.

        Returns
        -------
        bool

        """
        return self.order_status in (
            OrderStatus.ACCEPTED,
            OrderStatus.TRIGGERED,
            OrderStatus.PENDING_CANCEL,
            OrderStatus.PENDING_UPDATE,
            OrderStatus.PARTIALLY_FILLED,
        )

    def is_order_updated(self, order: Order) -> bool:
        """
        Return whether the order has been updated based on this report.

        Parameters
        ----------
        order : Order
            The order to compare against.

        Returns
        -------
        bool

        """
        if order.has_price and self.price and order.price != self.price:
            return True

        if (
            order.has_trigger_price
            and self.trigger_price
            and order.trigger_price != self.trigger_price
        ):
            return True

        return order.quantity != self.quantity

    def __eq__(self, other: object) -> bool:
        if other is None:
            return False
        if not isinstance(other, OrderStatusReport):
            return False
        return (
            self.account_id == other.account_id
            and self.instrument_id == other.instrument_id
            and self.venue_order_id == other.venue_order_id
            and self.ts_accepted == other.ts_accepted
        )

    __hash__: None = None  # type: ignore[assignment]  # Explicitly unhashable

    def __repr__(self) -> str:
        linked_ids = [o.value for o in self.linked_order_ids] if self.linked_order_ids else None
        return (
            f"{type(self).__name__}("
            f"account_id={self.account_id}, "
            f"instrument_id={self.instrument_id}, "
            f"client_order_id={self.client_order_id}, "
            f"order_list_id={self.order_list_id}, "  # Can be None
            f"venue_order_id={self.venue_order_id}, "  # Can be None
            f"venue_position_id={self.venue_position_id}, "  # Can be None
            f"linked_order_ids={linked_ids}, "
            f"parent_order_id={self.parent_order_id}, "
            f"order_side={order_side_to_str(self.order_side)}, "
            f"order_type={order_type_to_str(self.order_type)}, "
            f"contingency_type={contingency_type_to_str(self.contingency_type)}, "
            f"time_in_force={time_in_force_to_str(self.time_in_force)}, "
            f"expire_time={self.expire_time}, "
            f"order_status={order_status_to_str(self.order_status)}, "
            f"price={self.price}, "
            f"trigger_price={self.trigger_price}, "
            f"trigger_type={trigger_type_to_str(self.trigger_type)}, "
            f"limit_offset={self.limit_offset}, "
            f"trailing_offset={self.trailing_offset}, "
            f"trailing_offset_type={trailing_offset_type_to_str(self.trailing_offset_type) if self.trailing_offset_type else None}, "
            f"quantity={self.quantity.to_formatted_str()}, "
            f"filled_qty={self.filled_qty.to_formatted_str()}, "
            f"leaves_qty={self.leaves_qty.to_formatted_str()}, "
            f"display_qty={self.display_qty}, "
            f"avg_px={self.avg_px}, "
            f"post_only={self.post_only}, "
            f"reduce_only={self.reduce_only}, "
            f"cancel_reason={self.cancel_reason}, "
            f"report_id={self.id}, "
            f"ts_accepted={self.ts_accepted}, "
            f"ts_triggered={self.ts_triggered}, "
            f"ts_last={self.ts_last}, "
            f"ts_init={self.ts_init})"
        )

    def to_dict(self) -> dict[str, Any]:
        """
        Return a dictionary representation of this object.

        Returns
        -------
        dict[str, Any]

        """
        return {
            "type": type(self).__name__,
            "account_id": self.account_id.value,
            "instrument_id": self.instrument_id.value,
            "venue_order_id": self.venue_order_id.value,
            "order_side": self.order_side.value,
            "order_type": self.order_type.value,
            "time_in_force": self.time_in_force.value,
            "order_status": self.order_status.value,
            "quantity": str(self.quantity),
            "filled_qty": str(self.filled_qty),
            "report_id": self.id.value,
            "ts_accepted": self.ts_accepted,
            "ts_last": self.ts_last,
            "ts_init": self.ts_init,
            "client_order_id": self.client_order_id.value if self.client_order_id else None,
            "order_list_id": self.order_list_id.value if self.order_list_id else None,
            "venue_position_id": self.venue_position_id.value if self.venue_position_id else None,
            "linked_order_ids": (
                [o.value for o in self.linked_order_ids] if self.linked_order_ids else None
            ),
            "parent_order_id": self.parent_order_id.value if self.parent_order_id else None,
            "contingency_type": self.contingency_type.value,
            "expire_time": self.expire_time.isoformat() if self.expire_time else None,
            "price": str(self.price) if self.price else None,
            "trigger_price": str(self.trigger_price) if self.trigger_price else None,
            "trigger_type": self.trigger_type.value,
            "limit_offset": str(self.limit_offset) if self.limit_offset else None,
            "trailing_offset": str(self.trailing_offset) if self.trailing_offset else None,
            "trailing_offset_type": self.trailing_offset_type.value
            if self.trailing_offset_type
            else None,
            "avg_px": str(self.avg_px) if self.avg_px else None,
            "display_qty": str(self.display_qty) if self.display_qty else None,
            "post_only": self.post_only,
            "reduce_only": self.reduce_only,
            "cancel_reason": self.cancel_reason,
            "ts_triggered": self.ts_triggered,
        }

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> OrderStatusReport:
        """
        Return an order status report from the given dict values.

        Parameters
        ----------
        values : dict[str, Any]
            The values for initialization.

        Returns
        -------
        OrderStatusReport

        """
        return cls(
            account_id=AccountId(values["account_id"]),
            instrument_id=InstrumentId.from_str(values["instrument_id"]),
            venue_order_id=VenueOrderId(values["venue_order_id"]),
            order_side=OrderSide(values["order_side"]),
            order_type=OrderType(values["order_type"]),
            time_in_force=TimeInForce(values["time_in_force"]),
            order_status=OrderStatus(values["order_status"]),
            quantity=Quantity.from_str(values["quantity"]),
            filled_qty=Quantity.from_str(values["filled_qty"]),
            report_id=UUID4.from_str(values["report_id"]),
            ts_accepted=values["ts_accepted"],
            ts_last=values["ts_last"],
            ts_init=values["ts_init"],
            client_order_id=(
                ClientOrderId(values["client_order_id"]) if values["client_order_id"] else None
            ),
            order_list_id=OrderListId(values["order_list_id"]) if values["order_list_id"] else None,
            venue_position_id=(
                PositionId(values["venue_position_id"]) if values["venue_position_id"] else None
            ),
            linked_order_ids=(
                [ClientOrderId(value) for value in values.get("linked_order_ids") or []] or None
            ),
            parent_order_id=(
                ClientOrderId(values["parent_order_id"]) if values.get("parent_order_id") else None
            ),
            contingency_type=ContingencyType(values["contingency_type"]),
            expire_time=(
                datetime.fromisoformat(values["expire_time"]) if values["expire_time"] else None
            ),
            price=Price.from_str(values["price"]) if values["price"] else None,
            trigger_price=(
                Price.from_str(values["trigger_price"]) if values["trigger_price"] else None
            ),
            trigger_type=TriggerType(values["trigger_type"]),
            limit_offset=Decimal(values["limit_offset"]) if values["limit_offset"] else None,
            trailing_offset=(
                Decimal(values["trailing_offset"]) if values["trailing_offset"] else None
            ),
            trailing_offset_type=(
                TrailingOffsetType(values["trailing_offset_type"])
                if values["trailing_offset_type"] is not None
                else None
            ),
            avg_px=Decimal(values["avg_px"]) if values["avg_px"] else None,
            display_qty=Quantity.from_str(values["display_qty"]) if values["display_qty"] else None,
            post_only=values["post_only"],
            reduce_only=values["reduce_only"],
            cancel_reason=values["cancel_reason"],
            ts_triggered=values["ts_triggered"],
        )

    def to_pyo3(self) -> nautilus_pyo3.OrderStatusReport:
        return nautilus_pyo3.OrderStatusReport(
            account_id=nautilus_pyo3.AccountId(self.account_id.value),
            instrument_id=nautilus_pyo3.InstrumentId.from_str(self.instrument_id.value),
            venue_order_id=nautilus_pyo3.VenueOrderId(self.venue_order_id.value),
            order_side=order_side_to_pyo3(self.order_side),
            order_type=order_type_to_pyo3(self.order_type),
            time_in_force=time_in_force_to_pyo3(self.time_in_force),
            order_status=order_status_to_pyo3(self.order_status),
            quantity=nautilus_pyo3.Quantity.from_str(str(self.quantity)),
            filled_qty=nautilus_pyo3.Quantity.from_str(str(self.filled_qty)),
            ts_accepted=self.ts_accepted,
            ts_last=self.ts_last,
            ts_init=self.ts_init,
            client_order_id=(
                nautilus_pyo3.ClientOrderId(self.client_order_id.value)
                if self.client_order_id
                else None
            ),
            order_list_id=(
                nautilus_pyo3.OrderListId(self.order_list_id.value) if self.order_list_id else None
            ),
            venue_position_id=(
                nautilus_pyo3.PositionId(self.venue_position_id.value)
                if self.venue_position_id
                else None
            ),
            linked_order_ids=(
                [nautilus_pyo3.ClientOrderId(oid.value) for oid in self.linked_order_ids]
                if self.linked_order_ids
                else None
            ),
            parent_order_id=(
                nautilus_pyo3.ClientOrderId(self.parent_order_id.value)
                if self.parent_order_id
                else None
            ),
            contingency_type=contingency_type_to_pyo3(self.contingency_type),
            expire_time=(
                int(self.expire_time.timestamp() * 1_000_000_000) if self.expire_time else None
            ),
            price=nautilus_pyo3.Price.from_str(str(self.price)) if self.price else None,
            trigger_price=(
                nautilus_pyo3.Price.from_str(str(self.trigger_price))
                if self.trigger_price
                else None
            ),
            trigger_type=trigger_type_to_pyo3(self.trigger_type),
            limit_offset=self.limit_offset,
            trailing_offset=self.trailing_offset,
            trailing_offset_type=(
                None
                if self.trailing_offset_type is None
                else trailing_offset_type_to_pyo3(self.trailing_offset_type)
            ),
            avg_px=self.avg_px,
            display_qty=(
                nautilus_pyo3.Quantity.from_str(str(self.display_qty)) if self.display_qty else None
            ),
            post_only=self.post_only,
            reduce_only=self.reduce_only,
            cancel_reason=self.cancel_reason,
            ts_triggered=self.ts_triggered,
            report_id=nautilus_pyo3.UUID4.from_str(self.id.value),
        )

    @staticmethod
    def from_pyo3(pyo3_report: nautilus_pyo3.OrderStatusReport) -> OrderStatusReport:
        return OrderStatusReport(
            account_id=AccountId(pyo3_report.account_id.value),
            instrument_id=InstrumentId.from_str(pyo3_report.instrument_id.value),
            venue_order_id=VenueOrderId(pyo3_report.venue_order_id.value),
            order_side=order_side_from_pyo3(pyo3_report.order_side),
            order_type=order_type_from_pyo3(pyo3_report.order_type),
            time_in_force=time_in_force_from_pyo3(pyo3_report.time_in_force),
            order_status=order_status_from_pyo3(pyo3_report.order_status),
            quantity=Quantity.from_str(str(pyo3_report.quantity)),
            filled_qty=Quantity.from_str(str(pyo3_report.filled_qty)),
            ts_accepted=pyo3_report.ts_accepted,
            ts_last=pyo3_report.ts_last,
            ts_init=pyo3_report.ts_init,
            client_order_id=(
                ClientOrderId(pyo3_report.client_order_id.value)
                if pyo3_report.client_order_id
                else None
            ),
            report_id=UUID4.from_str(pyo3_report.report_id.value),
            order_list_id=(
                OrderListId(pyo3_report.order_list_id.value) if pyo3_report.order_list_id else None
            ),
            venue_position_id=(
                PositionId(pyo3_report.venue_position_id.value)
                if pyo3_report.venue_position_id
                else None
            ),
            linked_order_ids=(
                [ClientOrderId(str(oid.value)) for oid in pyo3_report.linked_order_ids]
                if pyo3_report.linked_order_ids
                else None
            ),
            parent_order_id=(
                ClientOrderId(str(pyo3_report.parent_order_id.value))
                if pyo3_report.parent_order_id
                else None
            ),
            contingency_type=contingency_type_from_pyo3(pyo3_report.contingency_type),
            expire_time=pd.Timestamp(pyo3_report.expire_time) if pyo3_report.expire_time else None,
            price=Price.from_str(str(pyo3_report.price)) if pyo3_report.price else None,
            trigger_price=(
                Price.from_str(str(pyo3_report.trigger_price))
                if pyo3_report.trigger_price
                else None
            ),
            trigger_type=(
                TriggerType(pyo3_report.trigger_type.value)
                if pyo3_report.trigger_type
                else TriggerType.NO_TRIGGER
            ),
            limit_offset=pyo3_report.limit_offset,
            trailing_offset=pyo3_report.trailing_offset,
            trailing_offset_type=(
                TrailingOffsetType(pyo3_report.trailing_offset_type.value)
                if pyo3_report.trailing_offset_type is not None
                else None
            ),
            avg_px=pyo3_report.avg_px,
            display_qty=(
                Quantity.from_str(str(pyo3_report.display_qty)) if pyo3_report.display_qty else None
            ),
            post_only=pyo3_report.post_only,
            reduce_only=pyo3_report.reduce_only,
            cancel_reason=pyo3_report.cancel_reason,
            ts_triggered=pyo3_report.ts_triggered,
        )


class FillReport(ExecutionReport):
    """
    Represents a report of a single order fill.

    Parameters
    ----------
    account_id : AccountId
        The account ID for the report.
    instrument_id : InstrumentId
        The reported instrument ID for the trade.
    venue_order_id : VenueOrderId
        The reported venue order ID (assigned by the venue) for the trade.
    trade_id : TradeId
        The reported trade match ID (assigned by the venue).
    order_side : OrderSide {``BUY``, ``SELL``}
        The reported order side for the trade.
    last_qty : Quantity
        The reported quantity of the trade.
    last_px : Price
        The reported price of the trade.
    commission : Money
        The reported commission for the trade.
        If no commission then use a zero `Money` amount of the commission currency.
    liquidity_side : LiquiditySide {``NO_LIQUIDITY_SIDE``, ``MAKER``, ``TAKER``}
        The reported liquidity side for the trade.
    report_id : UUID4
        The report ID.
    ts_event : int
        UNIX timestamp (nanoseconds) when the trade occurred.
    ts_init : int
        UNIX timestamp (nanoseconds) when the object was initialized.
    client_order_id : ClientOrderId, optional
        The reported client order ID for the trade.
    venue_position_id : PositionId, optional
        The reported venue position ID for the trade. If the trading venue has
        assigned a position ID / ticket for the trade then pass that here,
        otherwise pass ``None`` and the execution engine OMS will handle
        position ID resolution.

    Raises
    ------
    ValueError
        If `last_qty` is not positive (> 0).

    """

    def __init__(
        self,
        account_id: AccountId,
        instrument_id: InstrumentId,
        venue_order_id: VenueOrderId,
        trade_id: TradeId,
        order_side: OrderSide,
        last_qty: Quantity,
        last_px: Price,
        commission: Money,
        liquidity_side: LiquiditySide,
        report_id: UUID4,
        ts_event: int,
        ts_init: int,
        client_order_id: ClientOrderId | None = None,  # (None if external order)
        venue_position_id: PositionId | None = None,
    ) -> None:
        PyCondition.positive(last_qty, "last_qty")

        super().__init__(
            account_id,
            instrument_id,
            report_id,
            ts_init,
        )
        self.client_order_id = client_order_id
        self.venue_order_id = venue_order_id
        self.venue_position_id = venue_position_id
        self.trade_id = trade_id
        self.order_side = order_side
        self.last_qty = last_qty
        self.last_px = last_px
        self.commission = commission
        self.liquidity_side = liquidity_side
        self.ts_event = ts_event

    def __eq__(self, other: object) -> bool:
        if other is None:
            return False
        if not isinstance(other, FillReport):
            return False
        return (
            self.account_id == other.account_id
            and self.instrument_id == other.instrument_id
            and self.venue_order_id == other.venue_order_id
            and self.trade_id == other.trade_id
            and self.ts_event == other.ts_event
        )

    __hash__: None = None  # type: ignore[assignment]  # Explicitly unhashable

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}("
            f"account_id={self.account_id}, "
            f"instrument_id={self.instrument_id}, "
            f"client_order_id={self.client_order_id}, "
            f"venue_order_id={self.venue_order_id}, "
            f"venue_position_id={self.venue_position_id}, "
            f"trade_id={self.trade_id}, "
            f"order_side={order_side_to_str(self.order_side)}, "
            f"last_qty={self.last_qty.to_formatted_str()}, "
            f"last_px={self.last_px.to_formatted_str()}, "
            f"commission={self.commission.to_formatted_str() if self.commission is not None else None}, "
            f"liquidity_side={liquidity_side_to_str(self.liquidity_side)}, "
            f"report_id={self.id}, "
            f"ts_event={self.ts_event}, "
            f"ts_init={self.ts_init})"
        )

    def to_dict(self) -> dict[str, Any]:
        """
        Return a dictionary representation of this object.

        Returns
        -------
        dict[str, Any]

        """
        return {
            "type": type(self).__name__,
            "account_id": self.account_id.value,
            "instrument_id": self.instrument_id.value,
            "venue_order_id": self.venue_order_id.value,
            "trade_id": self.trade_id.value,
            "order_side": self.order_side.value,
            "last_qty": str(self.last_qty),
            "last_px": str(self.last_px),
            "commission": str(self.commission),
            "liquidity_side": self.liquidity_side.value,
            "report_id": self.id.value,
            "ts_event": self.ts_event,
            "ts_init": self.ts_init,
            "client_order_id": self.client_order_id.value if self.client_order_id else None,
            "venue_position_id": self.venue_position_id.value if self.venue_position_id else None,
        }

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> FillReport:
        """
        Return a fill report from the given dict values.

        Parameters
        ----------
        values : dict[str, Any]
            The values for initialization.

        Returns
        -------
        FillReport

        """
        return cls(
            account_id=AccountId(values["account_id"]),
            instrument_id=InstrumentId.from_str(values["instrument_id"]),
            venue_order_id=VenueOrderId(values["venue_order_id"]),
            trade_id=TradeId(values["trade_id"]),
            order_side=OrderSide(values["order_side"]),
            last_qty=Quantity.from_str(values["last_qty"]),
            last_px=Price.from_str(values["last_px"]),
            commission=Money.from_str(values["commission"]),
            liquidity_side=LiquiditySide(values["liquidity_side"]),
            report_id=UUID4.from_str(values["report_id"]),
            ts_event=values["ts_event"],
            ts_init=values["ts_init"],
            client_order_id=(
                ClientOrderId(values["client_order_id"]) if values["client_order_id"] else None
            ),
            venue_position_id=(
                PositionId(values["venue_position_id"]) if values["venue_position_id"] else None
            ),
        )

    def to_pyo3(self) -> nautilus_pyo3.FillReport:
        return nautilus_pyo3.FillReport(
            account_id=nautilus_pyo3.AccountId(self.account_id.value),
            instrument_id=nautilus_pyo3.InstrumentId.from_str(self.instrument_id.value),
            venue_order_id=nautilus_pyo3.VenueOrderId(self.venue_order_id.value),
            trade_id=nautilus_pyo3.TradeId(self.trade_id.value),
            order_side=order_side_to_pyo3(self.order_side),
            last_qty=nautilus_pyo3.Quantity.from_str(str(self.last_qty)),
            last_px=nautilus_pyo3.Price.from_str(str(self.last_px)),
            commission=nautilus_pyo3.Money.from_str(str(self.commission)),
            liquidity_side=getattr(nautilus_pyo3.LiquiditySide, self.liquidity_side.name),
            ts_event=self.ts_event,
            ts_init=self.ts_init,
            client_order_id=(
                nautilus_pyo3.ClientOrderId(self.client_order_id.value)
                if self.client_order_id
                else None
            ),
            venue_position_id=(
                nautilus_pyo3.PositionId(self.venue_position_id.value)
                if self.venue_position_id
                else None
            ),
            report_id=nautilus_pyo3.UUID4.from_str(self.id.value),
        )

    @staticmethod
    def from_pyo3(pyo3_report: nautilus_pyo3.FillReport) -> FillReport:
        return FillReport(
            account_id=AccountId(pyo3_report.account_id.value),
            instrument_id=InstrumentId.from_str(pyo3_report.instrument_id.value),
            venue_order_id=VenueOrderId(pyo3_report.venue_order_id.value),
            trade_id=TradeId(pyo3_report.trade_id.value),
            order_side=order_side_from_pyo3(pyo3_report.order_side),
            last_qty=Quantity.from_str(str(pyo3_report.last_qty)),
            last_px=Price.from_str(str(pyo3_report.last_px)),
            commission=Money.from_str(str(pyo3_report.commission)),
            liquidity_side=liquidity_side_from_pyo3(pyo3_report.liquidity_side),
            report_id=UUID4.from_str(pyo3_report.report_id.value),
            ts_event=pyo3_report.ts_event,
            ts_init=pyo3_report.ts_init,
            client_order_id=(
                ClientOrderId(pyo3_report.client_order_id.value)
                if pyo3_report.client_order_id
                else None
            ),
            venue_position_id=(
                PositionId(pyo3_report.venue_position_id.value)
                if pyo3_report.venue_position_id
                else None
            ),
        )


class PositionStatusReport(ExecutionReport):
    """
    Represents a position status at a point in time.

    Parameters
    ----------
    account_id : AccountId
        The account ID for the report.
    instrument_id : InstrumentId
        The reported instrument ID for the position.
    position_side : PositionSide {``FLAT``, ``LONG``, ``SHORT``}
        The reported position side at the exchange.
    quantity : Quantity
        The reported position quantity at the exchange.
    report_id : UUID4
        The report ID.
    ts_last : int
        UNIX timestamp (nanoseconds) of the last position change.
    ts_init : int
        UNIX timestamp (nanoseconds) when the object was initialized.
    venue_position_id : PositionId, optional
        The reported venue position ID (assigned by the venue). If the trading
        venue has assigned a position ID / ticket for the trade then pass that
        here, otherwise pass ``None`` and the execution engine OMS will handle
        position ID resolution.
    avg_px_open : Decimal, optional
        The reported position average open price.

    """

    def __init__(
        self,
        account_id: AccountId,
        instrument_id: InstrumentId,
        position_side: PositionSide,
        quantity: Quantity,
        report_id: UUID4,
        ts_last: int,
        ts_init: int,
        venue_position_id: PositionId | None = None,
        avg_px_open: Decimal | None = None,
    ) -> None:
        super().__init__(
            account_id,
            instrument_id,
            report_id,
            ts_init,
        )
        self.venue_position_id = venue_position_id
        self.position_side = position_side
        self.quantity = quantity
        self.avg_px_open = avg_px_open
        self.signed_decimal_qty = (
            -self.quantity.as_decimal()
            if position_side == PositionSide.SHORT
            else self.quantity.as_decimal()
        )
        self.ts_last = ts_last

    @staticmethod
    def create_flat(
        account_id: AccountId,
        instrument_id: InstrumentId,
        size_precision: int,
        ts_init: int,
        report_id: UUID4 | None = None,
    ) -> PositionStatusReport:
        return PositionStatusReport(
            account_id=account_id,
            instrument_id=instrument_id,
            position_side=PositionSide.FLAT,
            quantity=Quantity.zero(size_precision),
            report_id=report_id or UUID4(),
            ts_last=ts_init,
            ts_init=ts_init,
        )

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}("
            f"account_id={self.account_id}, "
            f"instrument_id={self.instrument_id}, "
            f"venue_position_id={self.venue_position_id}, "
            f"position_side={position_side_to_str(self.position_side)}, "
            f"quantity={self.quantity.to_formatted_str()}, "
            f"avg_px_open={self.avg_px_open}, "
            f"signed_decimal_qty={self.signed_decimal_qty}, "
            f"report_id={self.id}, "
            f"ts_last={self.ts_last}, "
            f"ts_init={self.ts_init})"
        )

    def to_dict(self) -> dict[str, Any]:
        """
        Return a dictionary representation of this object.

        Returns
        -------
        dict[str, Any]

        """
        return {
            "type": type(self).__name__,
            "account_id": self.account_id.value,
            "instrument_id": self.instrument_id.value,
            "position_side": self.position_side.value,
            "quantity": str(self.quantity),
            "report_id": self.id.value,
            "ts_last": self.ts_last,
            "ts_init": self.ts_init,
            "venue_position_id": self.venue_position_id.value if self.venue_position_id else None,
            "avg_px_open": str(self.avg_px_open) if self.avg_px_open else None,
        }

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> PositionStatusReport:
        """
        Return a position status report from the given dict values.

        Parameters
        ----------
        values : dict[str, Any]
            The values for initialization.

        Returns
        -------
        PositionStatusReport

        """
        return cls(
            account_id=AccountId(values["account_id"]),
            instrument_id=InstrumentId.from_str(values["instrument_id"]),
            position_side=PositionSide(values["position_side"]),
            quantity=Quantity.from_str(values["quantity"]),
            report_id=UUID4.from_str(values["report_id"]),
            ts_last=values["ts_last"],
            ts_init=values["ts_init"],
            venue_position_id=(
                PositionId(values["venue_position_id"]) if values["venue_position_id"] else None
            ),
            avg_px_open=(Decimal(values["avg_px_open"]) if values.get("avg_px_open") else None),
        )

    def to_pyo3(self) -> nautilus_pyo3.PositionStatusReport:
        return nautilus_pyo3.PositionStatusReport(
            account_id=nautilus_pyo3.AccountId(self.account_id.value),
            instrument_id=nautilus_pyo3.InstrumentId.from_str(self.instrument_id.value),
            position_side=getattr(nautilus_pyo3.PositionSide, self.position_side.name),
            quantity=nautilus_pyo3.Quantity.from_str(str(self.quantity)),
            ts_last=self.ts_last,
            ts_init=self.ts_init,
            report_id=nautilus_pyo3.UUID4.from_str(self.id.value),
            venue_position_id=(
                nautilus_pyo3.PositionId(self.venue_position_id.value)
                if self.venue_position_id
                else None
            ),
            avg_px_open=self.avg_px_open,
        )

    @staticmethod
    def from_pyo3(pyo3_report: nautilus_pyo3.PositionStatusReport) -> PositionStatusReport:
        return PositionStatusReport(
            account_id=AccountId(pyo3_report.account_id.value),
            instrument_id=InstrumentId.from_str(pyo3_report.instrument_id.value),
            position_side=position_side_from_pyo3(pyo3_report.position_side),
            quantity=Quantity.from_str(str(pyo3_report.quantity)),
            report_id=UUID4.from_str(pyo3_report.report_id.value),
            ts_last=pyo3_report.ts_last,
            ts_init=pyo3_report.ts_init,
            venue_position_id=(
                PositionId(pyo3_report.venue_position_id.value)
                if pyo3_report.venue_position_id
                else None
            ),
            avg_px_open=pyo3_report.avg_px_open,
        )


class ExecutionMassStatus(Document):
    """
    Represents an execution mass status report for an execution client - including
    status of all orders, trades for those orders and open positions.

    Parameters
    ----------
    venue : Venue
        The venue for the report.
    client_id : ClientId
        The client ID for the report.
    account_id : AccountId
        The account ID for the report.
    report_id : UUID4
        The report ID.
    ts_init : int
        UNIX timestamp (nanoseconds) when the object was initialized.

    """

    def __init__(
        self,
        client_id: ClientId,
        account_id: AccountId,
        venue: Venue | None,
        report_id: UUID4,
        ts_init: int,
    ) -> None:
        super().__init__(
            report_id,
            ts_init,
        )
        self.client_id = client_id
        self.account_id = account_id
        self.venue = venue

        self._order_reports: dict[VenueOrderId, OrderStatusReport] = {}
        self._fill_reports: dict[VenueOrderId, list[FillReport]] = {}
        self._position_reports: dict[InstrumentId, list[PositionStatusReport]] = {}

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}("
            f"client_id={self.client_id}, "
            f"account_id={self.account_id}, "
            f"venue={self.venue}, "
            f"order_reports={self._order_reports}, "
            f"fill_reports={self._fill_reports}, "
            f"position_reports={self._position_reports}, "
            f"report_id={self.id}, "
            f"ts_init={self.ts_init})"
        )

    @property
    def order_reports(self) -> dict[VenueOrderId, OrderStatusReport]:
        """
        The order status reports.

        Returns
        -------
        dict[VenueOrderId, OrderStatusReport]

        """
        return self._order_reports.copy()

    @property
    def fill_reports(self) -> dict[VenueOrderId, list[FillReport]]:
        """
        The fill reports.

        Returns
        -------
        dict[VenueOrderId, list[FillReport]

        """
        return self._fill_reports.copy()

    @property
    def position_reports(self) -> dict[InstrumentId, list[PositionStatusReport]]:
        """
        The position status reports.

        Returns
        -------
        dict[InstrumentId, list[PositionStatusReport]]

        """
        return self._position_reports.copy()

    def add_order_reports(self, reports: list[OrderStatusReport]) -> None:
        """
        Add the order reports to the mass status.

        Parameters
        ----------
        reports : list[OrderStatusReport]
            The list of reports to add.

        Raises
        ------
        TypeError
            If `reports` contains a type other than `OrderStatusReport`.

        """
        PyCondition.not_none(reports, "reports")

        for report in reports:
            self._order_reports[report.venue_order_id] = report

    def add_fill_reports(self, reports: list[FillReport]) -> None:
        """
        Add the fill reports to the mass status.

        Parameters
        ----------
        reports : list[FillReport]
            The list of reports to add.

        Raises
        ------
        TypeError
            If `reports` contains a type other than `FillReport`.

        """
        PyCondition.not_none(reports, "reports")

        # Sort reports by venue order ID
        for report in reports:
            if report.venue_order_id not in self._fill_reports:
                self._fill_reports[report.venue_order_id] = []
            self._fill_reports[report.venue_order_id].append(report)

    def add_position_reports(self, reports: list[PositionStatusReport]) -> None:
        """
        Add the position status reports to the mass status.

        Parameters
        ----------
        reports : list[PositionStatusReport]
            The reports to add.

        """
        PyCondition.not_none(reports, "reports")

        # Sort reports by instrument ID
        for report in reports:
            if report.instrument_id not in self._position_reports:
                self._position_reports[report.instrument_id] = []
            self._position_reports[report.instrument_id].append(report)

    def to_dict(self) -> dict[str, Any]:
        """
        Return a dictionary representation of this object.

        Returns
        -------
        dict[str, Any]

        """
        return {
            "type": type(self).__name__,
            "client_id": self.client_id.value,
            "account_id": self.account_id.value,
            "venue": self._get_venue_value(),
            "report_id": self.id.value,
            "ts_init": self.ts_init,
            "order_reports": {
                venue_order_id.value: report.to_dict()
                for venue_order_id, report in self._order_reports.items()
            },
            "fill_reports": {
                venue_order_id.value: [report.to_dict() for report in reports]
                for venue_order_id, reports in self._fill_reports.items()
            },
            "position_reports": {
                instrument_id.value: [report.to_dict() for report in reports]
                for instrument_id, reports in self._position_reports.items()
            },
        }

    def to_pyo3(self) -> nautilus_pyo3.ExecutionMassStatus:
        pyo3_mass_status = nautilus_pyo3.ExecutionMassStatus(
            client_id=nautilus_pyo3.ClientId(self.client_id.value),
            account_id=nautilus_pyo3.AccountId(self.account_id.value),
            venue=nautilus_pyo3.Venue(self._get_venue_value()),
            ts_init=self.ts_init,
            report_id=nautilus_pyo3.UUID4.from_str(self.id.value),
        )

        # Add order reports
        if self._order_reports:
            pyo3_order_reports = [report.to_pyo3() for report in self._order_reports.values()]
            pyo3_mass_status.add_order_reports(pyo3_order_reports)

        # Add fill reports
        if self._fill_reports:
            all_fill_reports = []
            for fills in self._fill_reports.values():
                all_fill_reports.extend([fill.to_pyo3() for fill in fills])
            pyo3_mass_status.add_fill_reports(all_fill_reports)

        # Add position reports
        if self._position_reports:
            all_position_reports = []
            for positions in self._position_reports.values():
                all_position_reports.extend([pos.to_pyo3() for pos in positions])
            pyo3_mass_status.add_position_reports(all_position_reports)

        return pyo3_mass_status

    def _get_venue_value(self) -> str:
        # Derive venue value from account_id if venue is None (for multi-venue brokers like IB).
        if self.venue is None:
            return self.account_id.get_issuer()

        return self.venue.value

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> ExecutionMassStatus:
        """
        Return an execution mass status from the given dict values.

        Parameters
        ----------
        values : dict[str, Any]
            The values for initialization.

        Returns
        -------
        ExecutionMassStatus

        """
        mass_status = cls(
            client_id=ClientId(values["client_id"]),
            account_id=AccountId(values["account_id"]),
            venue=Venue(values["venue"]),
            report_id=UUID4.from_str(values["report_id"]),
            ts_init=values["ts_init"],
        )

        # Restore order reports
        for venue_order_id_str, report_dict in values["order_reports"].items():
            venue_order_id = VenueOrderId(venue_order_id_str)
            report = OrderStatusReport.from_dict(report_dict)
            mass_status._order_reports[venue_order_id] = report

        # Restore fill reports
        for venue_order_id_str, report_dicts in values["fill_reports"].items():
            venue_order_id = VenueOrderId(venue_order_id_str)
            reports = [FillReport.from_dict(report_dict) for report_dict in report_dicts]
            mass_status._fill_reports[venue_order_id] = reports

        # Restore position reports
        for instrument_id_str, report_dicts in values["position_reports"].items():
            instrument_id = InstrumentId.from_str(instrument_id_str)
            reports = [PositionStatusReport.from_dict(report_dict) for report_dict in report_dicts]
            mass_status._position_reports[instrument_id] = reports

        return mass_status
