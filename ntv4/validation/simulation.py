"""Provider-neutral deterministic assembly for reviewed offline simulations."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import socket
from types import MappingProxyType
from typing import Any, Protocol
from unittest.mock import patch

from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.backtest.models import FillModel, LatencyModel, MakerTakerFeeModel
from nautilus_trader.config import BacktestEngineConfig, LoggingConfig
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Currency, Money

from .canonical import canonical_json_bytes
from .contracts import (
    DataRequirements,
    MarketType,
    SimulationRequirements,
    validate_simulation_requirements,
)


class NetworkAccessDisabled(RuntimeError):
    """A simulation attempted to open an external connection."""


def _deny_network(*_args: object, **_kwargs: object) -> None:
    raise NetworkAccessDisabled("network access is disabled during simulation")


class SimulationObservationRuntime(Protocol):
    """Non-returning input lifecycle used to drain actor observations safely."""

    def before_input(
        self,
        item: SimulationInput,
        input_total_order_key: tuple[str, str, str, str],
    ) -> None: ...

    def after_input(
        self,
        item: SimulationInput,
        input_total_order_key: tuple[str, str, str, str],
    ) -> None: ...

    def finalize(self) -> None: ...


class SimulationResultWriter(Protocol):
    """Non-returning external sink for an already actor-owned result."""

    def write_result(self, result: SimulationResult) -> None: ...


@contextmanager
def _network_disabled():
    with (
        patch.object(socket.socket, "connect", _deny_network),
        patch.object(socket.socket, "connect_ex", _deny_network),
        patch.object(socket, "create_connection", _deny_network),
    ):
        yield


@dataclass(frozen=True, slots=True)
class SimulationInput:
    stream_id: str
    instrument_id: str
    source_sequence: int
    data: object

    def __post_init__(self) -> None:
        if type(self.stream_id) is not str or not self.stream_id:
            raise ValueError("stream_id must be a nonempty exact string")
        if type(self.instrument_id) is not str or not self.instrument_id:
            raise ValueError("instrument_id must be a nonempty exact string")
        if type(self.source_sequence) is not int or self.source_sequence < 0:
            raise ValueError("source_sequence must be a nonnegative integer")
        ts_init = getattr(self.data, "ts_init", None)
        if type(ts_init) is not int or ts_init < 0:
            raise ValueError("simulation data must expose nonnegative integer ts_init")


def simulation_input_order_key(
    item: SimulationInput,
    requirements: SimulationRequirements,
) -> tuple[str, str, str, str]:
    if type(item) is not SimulationInput:
        raise TypeError("item must be an exact SimulationInput")
    if type(requirements) is not SimulationRequirements:
        raise TypeError("requirements must be exact SimulationRequirements")
    priority_by_stream = {
        rule.stream_id: rule.priority for rule in requirements.input_order
    }
    if item.stream_id not in priority_by_stream:
        raise ValueError(f"unresolved simulation stream: {item.stream_id}")
    return (
        str(item.data.ts_init),
        str(priority_by_stream[item.stream_id]),
        item.instrument_id,
        str(item.source_sequence),
    )


def ordered_simulation_inputs(
    inputs: Sequence[SimulationInput],
    requirements: SimulationRequirements,
) -> tuple[SimulationInput, ...]:
    if type(inputs) not in (list, tuple):
        raise TypeError("inputs must be an exact sequence")
    if type(requirements) is not SimulationRequirements:
        raise TypeError("requirements must be exact SimulationRequirements")
    frozen = tuple(inputs)
    if any(type(item) is not SimulationInput for item in frozen):
        raise TypeError("inputs must contain exact SimulationInput values")
    priority_by_stream = {
        rule.stream_id: rule.priority for rule in requirements.input_order
    }
    for item in frozen:
        if item.stream_id not in priority_by_stream:
            raise ValueError(f"unresolved simulation stream: {item.stream_id}")
        data_instrument = getattr(
            getattr(item.data, "bar_type", None), "instrument_id", None
        )
        if data_instrument is not None and str(data_instrument) != item.instrument_id:
            raise ValueError("simulation input instrument identity mismatch")
    keys = tuple(simulation_input_order_key(item, requirements) for item in frozen)
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate simulation input total-order key")
    return tuple(
        sorted(
            frozen,
            key=lambda item: (
                item.data.ts_init,
                priority_by_stream[item.stream_id],
                item.instrument_id,
                item.source_sequence,
            ),
        )
    )


def _enum_member(enum_type: type, name: str, field_name: str):
    try:
        return enum_type[name]
    except KeyError as exc:
        raise ValueError(f"unsupported {field_name}: {name}") from exc


def _enum_name(value: object) -> str:
    name = getattr(value, "name", None)
    return name if type(name) is str else str(value)


def _identity(value: object | None) -> str | None:
    if value is None:
        return None
    raw = getattr(value, "value", value)
    return str(raw)


def _quantity(value: object | None) -> str | None:
    return None if value is None else str(value)


def _project_orders(engine: BacktestEngine) -> tuple[dict[str, object], ...]:
    rows: list[dict[str, object]] = []
    for order in engine.cache.orders():
        terminal_event = next(
            (
                event
                for event in reversed(order.events)
                if type(event).__name__
                in {
                    "OrderCanceled",
                    "OrderDenied",
                    "OrderExpired",
                    "OrderRejected",
                }
            ),
            None,
        )
        rows.append(
            {
                "average_price": (
                    None if order.avg_px is None else float(order.avg_px).hex()
                ),
                "client_order_id": _identity(order.client_order_id),
                "filled_quantity": _quantity(order.filled_qty),
                "instrument_id": str(order.instrument_id),
                "order_side": _enum_name(order.side),
                "order_status": _enum_name(order.status),
                "order_type": _enum_name(order.order_type),
                "position_id": _identity(order.position_id),
                "quantity": _quantity(order.quantity),
                "terminal_event_type": (
                    None if terminal_event is None else type(terminal_event).__name__
                ),
                "terminal_reason": (
                    None
                    if terminal_event is None
                    else getattr(terminal_event, "reason", None)
                ),
                "time_in_force": _enum_name(order.time_in_force),
                "ts_init_ns": str(order.ts_init),
                "ts_last_ns": str(order.ts_last),
                "venue_order_id": _identity(order.venue_order_id),
            }
        )
    rows.sort(key=lambda item: str(item["client_order_id"]))
    return tuple(rows)


def _project_fills(engine: BacktestEngine) -> tuple[dict[str, object], ...]:
    rows: list[dict[str, object]] = []
    for order in engine.cache.orders():
        for event in order.events:
            if type(event).__name__ != "OrderFilled":
                continue
            commission = getattr(event, "commission", None)
            rows.append(
                {
                    "client_order_id": _identity(event.client_order_id),
                    "commission": None if commission is None else str(commission),
                    "instrument_id": str(event.instrument_id),
                    "last_price": _quantity(event.last_px),
                    "last_quantity": _quantity(event.last_qty),
                    "liquidity_side": _enum_name(event.liquidity_side),
                    "order_side": _enum_name(event.order_side),
                    "position_id": _identity(event.position_id),
                    "trade_id": _identity(event.trade_id),
                    "ts_event_ns": str(event.ts_event),
                    "venue_order_id": _identity(event.venue_order_id),
                }
            )
    rows.sort(
        key=lambda item: (
            str(item["ts_event_ns"]),
            str(item["client_order_id"]),
            str(item["trade_id"]),
        )
    )
    return tuple(rows)


def _project_positions(engine: BacktestEngine) -> tuple[dict[str, object], ...]:
    rows: list[dict[str, object]] = []
    for position in engine.cache.positions():
        rows.append(
            {
                "average_close_price": (
                    None
                    if not position.avg_px_close
                    else float(position.avg_px_close).hex()
                ),
                "average_open_price": float(position.avg_px_open).hex(),
                "instrument_id": str(position.instrument_id),
                "position_id": _identity(position.id),
                "quantity": _quantity(position.quantity),
                "realized_pnl": (
                    None
                    if position.realized_pnl is None
                    else str(position.realized_pnl)
                ),
                "side": _enum_name(position.side),
                "ts_closed_ns": (
                    None if not position.ts_closed else str(position.ts_closed)
                ),
                "ts_opened_ns": str(position.ts_opened),
            }
        )
    rows.sort(key=lambda item: str(item["position_id"]))
    return tuple(rows)


def _project_accounts(engine: BacktestEngine) -> tuple[dict[str, object], ...]:
    rows: list[dict[str, object]] = []
    for account in engine.cache.accounts():
        balances = []
        for currency in sorted(account.currencies(), key=lambda item: item.code):
            balances.append(
                {
                    "currency": currency.code,
                    "free": str(account.balance_free(currency)),
                    "locked": str(account.balance_locked(currency)),
                    "total": str(account.balance_total(currency)),
                }
            )
        commissions = []
        for currency, money in sorted(
            account.commissions().items(), key=lambda item: item[0].code
        ):
            commissions.append({"currency": currency.code, "money": str(money)})
        rows.append(
            {
                "account_id": _identity(account.id),
                "account_type": _enum_name(account.type),
                "balances": balances,
                "commissions": commissions,
                "event_count": account.event_count,
            }
        )
    rows.sort(key=lambda item: str(item["account_id"]))
    return tuple(rows)


def _freeze_projection(value: Mapping[str, object]) -> Mapping[str, object]:
    if type(value) is not dict:
        raise TypeError("actor projection must be an exact object")
    canonical = canonical_json_bytes(value)
    from .canonical import load_json_strict

    restored = load_json_strict(canonical)
    assert type(restored) is dict
    return MappingProxyType(restored)


@dataclass(frozen=True, slots=True)
class SimulationResult:
    summary_bytes: bytes
    summary_sha256: str
    input_order_keys: tuple[tuple[str, ...], ...]
    orders: tuple[Mapping[str, object], ...]
    fills: tuple[Mapping[str, object], ...]
    positions: tuple[Mapping[str, object], ...]
    actor_projection: Mapping[str, object]
    strategy_local_accounting: Mapping[str, object]
    native_accounting: tuple[Mapping[str, object], ...]

    def __post_init__(self) -> None:
        if self.summary_sha256 != hashlib.sha256(self.summary_bytes).hexdigest():
            raise ValueError("simulation summary SHA-256 mismatch")


class DeterministicSimulationRunner:
    """Build one fresh engine exclusively from typed simulation requirements."""

    __slots__ = (
        "_data_requirements",
        "_disposed",
        "_inputs",
        "_instruments",
        "_native_account_configuration",
        "_requirements",
        "_ran",
        "engine",
    )

    def __init__(
        self,
        requirements: SimulationRequirements,
        data_requirements: DataRequirements,
    ) -> None:
        validate_simulation_requirements(requirements, data_requirements)
        if requirements.random_seed != requirements.fill_model.random_seed:
            raise ValueError("simulation and fill-model random seeds must match")
        if requirements.fee_model.model_id != "maker_taker":
            raise ValueError("unsupported fee model")
        self._requirements = requirements
        self._data_requirements = data_requirements
        self._inputs: tuple[SimulationInput, ...] = ()
        self._instruments: list[object] = []
        self._ran = False
        self._disposed = False

        account = requirements.account
        engine_settings = requirements.engine
        fill = requirements.fill_model
        latency = requirements.latency
        currency = Currency.from_str(account.base_currency)
        account_type = _enum_member(AccountType, account.account_type, "account_type")
        oms_type = _enum_member(OmsType, account.oms_type, "oms_type")
        native_base_currency = (
            None
            if account_type is AccountType.CASH
            and data_requirements.market_type is MarketType.SPOT
            else currency
        )
        starting_balance = Money.from_str(f"{account.starting_balance} {currency.code}")
        self._native_account_configuration = MappingProxyType(
            {
                "account_type": account.account_type,
                "allow_cash_borrowing": account.allow_cash_borrowing,
                "base_currency": (
                    None if native_base_currency is None else native_base_currency.code
                ),
                "default_leverage": account.leverage,
                "frozen_account": account.frozen_account,
                "market_type": data_requirements.market_type.value,
                "oms_type": account.oms_type,
                "starting_balance": str(starting_balance),
                "starting_balance_currency": currency.code,
            }
        )
        self.engine = BacktestEngine(
            config=BacktestEngineConfig(
                logging=LoggingConfig(bypass_logging=True),
                run_analysis=False,
            )
        )
        self.engine.add_venue(
            venue=Venue(account.venue),
            oms_type=oms_type,
            account_type=account_type,
            base_currency=native_base_currency,
            starting_balances=[starting_balance],
            default_leverage=Decimal(account.leverage),
            fill_model=FillModel(
                prob_fill_on_limit=float(fill.probability_fill_on_limit),
                prob_slippage=float(fill.probability_slippage),
                random_seed=fill.random_seed,
            ),
            fee_model=MakerTakerFeeModel(),
            latency_model=LatencyModel(
                base_latency_nanos=int(latency.base_ns),
                insert_latency_nanos=int(latency.insert_ns),
                update_latency_nanos=int(latency.update_ns),
                cancel_latency_nanos=int(latency.cancel_ns),
            ),
            routing=engine_settings.routing,
            use_position_ids=engine_settings.use_position_ids,
            use_random_ids=engine_settings.use_random_ids,
            use_reduce_only=engine_settings.honor_reduce_only,
            use_message_queue=engine_settings.internal_message_queue,
            use_market_order_acks=fill.use_market_order_acks,
            bar_execution=engine_settings.bar_execution,
            bar_adaptive_high_low_ordering=(engine_settings.adaptive_high_low_ordering),
            trade_execution=engine_settings.trade_execution,
            liquidity_consumption=engine_settings.liquidity_consumption,
            queue_position=engine_settings.queue_position,
            allow_cash_borrowing=account.allow_cash_borrowing,
            frozen_account=account.frozen_account,
            price_protection_points=1 if fill.price_protection else None,
        )

    @property
    def settings_document(self) -> dict[str, object]:
        return {
            "simulation_requirements": self._requirements.to_dict(),
            "native_account_configuration": dict(self._native_account_configuration),
        }

    def add_instrument(self, instrument: object) -> None:
        if self._ran:
            raise RuntimeError("cannot add an instrument after simulation")
        instrument_id = getattr(instrument, "id", None)
        if instrument_id is None:
            raise TypeError("instrument must expose an ID")
        venue = getattr(instrument_id, "venue", None)
        if _identity(venue) != self._requirements.account.venue:
            raise ValueError("instrument venue mismatch")
        if self._native_account_configuration["base_currency"] is None:
            quote_currency = getattr(instrument, "quote_currency", None)
            quote_code = getattr(quote_currency, "code", None)
            if quote_code != self._requirements.account.base_currency:
                raise ValueError("instrument quote-currency authority mismatch")
        maker_fee = Decimal(str(getattr(instrument, "maker_fee", "")))
        taker_fee = Decimal(str(getattr(instrument, "taker_fee", "")))
        if maker_fee != Decimal(self._requirements.fee_model.maker_fee):
            raise ValueError("instrument maker fee authority mismatch")
        if taker_fee != Decimal(self._requirements.fee_model.taker_fee):
            raise ValueError("instrument taker fee authority mismatch")
        self.engine.add_instrument(instrument)
        self._instruments.append(instrument)

    def add_inputs(self, inputs: Sequence[SimulationInput]) -> None:
        if self._ran:
            raise RuntimeError("cannot add inputs after simulation")
        ordered = ordered_simulation_inputs(inputs, self._requirements)
        known_instruments = {str(item.id) for item in self._instruments}
        if any(item.instrument_id not in known_instruments for item in ordered):
            raise ValueError("simulation input references an unknown instrument")
        self._inputs = ordered

    def run(
        self,
        actor: object,
        *,
        actor_projection: Callable[[Any], Mapping[str, object]],
        strategy_local_accounting: Callable[[Any], Mapping[str, object]],
        observation_runtime: SimulationObservationRuntime | None = None,
        result_writer: SimulationResultWriter | None = None,
    ) -> SimulationResult:
        if self._ran:
            raise RuntimeError("simulation runner is single-use")
        if not self._instruments or not self._inputs:
            raise RuntimeError("simulation requires instruments and ordered inputs")
        if not callable(actor_projection):
            raise TypeError("actor_projection must be callable")
        if not callable(strategy_local_accounting):
            raise TypeError("strategy_local_accounting must be callable")
        if observation_runtime is not None:
            for method_name in ("before_input", "after_input", "finalize"):
                if not callable(getattr(observation_runtime, method_name, None)):
                    raise TypeError(
                        "observation_runtime must provide non-returning "
                        "before_input, after_input, and finalize methods"
                    )
        if result_writer is not None and not callable(
            getattr(result_writer, "write_result", None)
        ):
            raise TypeError("result_writer must provide non-returning write_result")
        self.engine.add_strategy(actor)
        with _network_disabled():
            for item in self._inputs:
                key = simulation_input_order_key(item, self._requirements)
                if observation_runtime is not None:
                    if observation_runtime.before_input(item, key) is not None:
                        raise TypeError("observation before_input returned a value")
                self.engine.add_data([item.data])
                self.engine.run(streaming=True)
                if observation_runtime is not None:
                    if observation_runtime.after_input(item, key) is not None:
                        raise TypeError("observation after_input returned a value")
                self.engine.clear_data()
            self.engine.end()
            if observation_runtime is not None:
                if observation_runtime.finalize() is not None:
                    raise TypeError("observation finalize returned a value")
        self._ran = True

        projection = _freeze_projection(actor_projection(actor))
        local_accounting = _freeze_projection(strategy_local_accounting(actor))
        orders = _project_orders(self.engine)
        fills = _project_fills(self.engine)
        positions = _project_positions(self.engine)
        native_accounting = _project_accounts(self.engine)
        input_order_keys = tuple(
            simulation_input_order_key(item, self._requirements)
            for item in self._inputs
        )
        summary = {
            "schema_version": "nt-v4-simulation-summary/v1",
            "simulation_requirements": self._requirements.to_dict(),
            "native_account_configuration": dict(self._native_account_configuration),
            "input_total_order_keys": [list(item) for item in input_order_keys],
            "orders": list(orders),
            "fills": list(fills),
            "positions": list(positions),
            "actor_projection": dict(projection),
            "strategy_local_accounting": dict(local_accounting),
            "native_accounting": list(native_accounting),
        }
        body = canonical_json_bytes(summary)
        result = SimulationResult(
            summary_bytes=body,
            summary_sha256=hashlib.sha256(body).hexdigest(),
            input_order_keys=input_order_keys,
            orders=tuple(MappingProxyType(item) for item in orders),
            fills=tuple(MappingProxyType(item) for item in fills),
            positions=tuple(MappingProxyType(item) for item in positions),
            actor_projection=projection,
            strategy_local_accounting=local_accounting,
            native_accounting=tuple(
                MappingProxyType(item) for item in native_accounting
            ),
        )
        if result_writer is not None:
            if result_writer.write_result(result) is not None:
                raise TypeError("result_writer write_result returned a value")
        return result

    def dispose(self) -> None:
        if not self._disposed:
            self.engine.dispose()
            self._disposed = True


__all__ = [
    "DeterministicSimulationRunner",
    "NetworkAccessDisabled",
    "SimulationObservationRuntime",
    "SimulationResultWriter",
    "SimulationInput",
    "SimulationResult",
    "ordered_simulation_inputs",
    "simulation_input_order_key",
]
