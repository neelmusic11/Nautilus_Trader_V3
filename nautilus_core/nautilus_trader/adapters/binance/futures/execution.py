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

import asyncio
from asyncio import TaskGroup
from datetime import UTC
from datetime import datetime
from decimal import Decimal

import msgspec

from nautilus_trader.accounting.accounts.margin import MarginAccount
from nautilus_trader.adapters.binance.common.constants import BINANCE_FUTURES_ALGO_ORDER_TYPES
from nautilus_trader.adapters.binance.common.enums import BinanceAccountType
from nautilus_trader.adapters.binance.common.enums import BinanceEnvironment
from nautilus_trader.adapters.binance.common.enums import BinanceErrorCode
from nautilus_trader.adapters.binance.common.enums import BinanceExecutionType
from nautilus_trader.adapters.binance.common.enums import BinanceFuturesPositionSide
from nautilus_trader.adapters.binance.common.symbol import BinanceSymbol
from nautilus_trader.adapters.binance.config import BinanceExecClientConfig
from nautilus_trader.adapters.binance.execution import _CAPITAL_PG_BIGINT_MAX
from nautilus_trader.adapters.binance.execution import BinanceCommonExecutionClient
from nautilus_trader.adapters.binance.execution import _mark_reconciliation_reports_failed
from nautilus_trader.adapters.binance.execution import _merge_reconciliation_report_health
from nautilus_trader.adapters.binance.execution import _normalize_reconciliation_symbols
from nautilus_trader.adapters.binance.execution import _ReconciliationReports
from nautilus_trader.adapters.binance.futures.enums import BinanceFuturesEnumParser
from nautilus_trader.adapters.binance.futures.enums import BinanceFuturesEventType
from nautilus_trader.adapters.binance.futures.enums import BinanceFuturesMarginType
from nautilus_trader.adapters.binance.futures.http.account import BinanceFuturesAccountHttpAPI
from nautilus_trader.adapters.binance.futures.http.market import BinanceFuturesMarketHttpAPI
from nautilus_trader.adapters.binance.futures.providers import BinanceFuturesInstrumentProvider
from nautilus_trader.adapters.binance.futures.schemas.account import BinanceFuturesAccountInfo
from nautilus_trader.adapters.binance.futures.schemas.account import BinanceFuturesAlgoOrder
from nautilus_trader.adapters.binance.futures.schemas.account import BinanceFuturesDualSidePosition
from nautilus_trader.adapters.binance.futures.schemas.account import BinanceFuturesLeverage
from nautilus_trader.adapters.binance.futures.schemas.account import BinanceFuturesPositionRisk
from nautilus_trader.adapters.binance.futures.schemas.account import BinanceFuturesSymbolConfig
from nautilus_trader.adapters.binance.futures.schemas.user import BinanceFuturesAccountUpdateMsg
from nautilus_trader.adapters.binance.futures.schemas.user import BinanceFuturesAlgoUpdateMsg
from nautilus_trader.adapters.binance.futures.schemas.user import BinanceFuturesOrderUpdateMsg
from nautilus_trader.adapters.binance.futures.schemas.user import BinanceFuturesTradeLiteMsg
from nautilus_trader.adapters.binance.futures.schemas.user import BinanceFuturesUserMsgData
from nautilus_trader.adapters.binance.http.client import BinanceHttpClient
from nautilus_trader.adapters.binance.http.error import BinanceError
from nautilus_trader.adapters.binance.http.error import get_binance_error_code
from nautilus_trader.cache.cache import Cache
from nautilus_trader.common.component import LiveClock
from nautilus_trader.common.component import MessageBus
from nautilus_trader.common.enums import LogColor
from nautilus_trader.core.correctness import PyCondition
from nautilus_trader.core.datetime import millis_to_nanos
from nautilus_trader.core.datetime import secs_to_millis
from nautilus_trader.core.uuid import UUID4
from nautilus_trader.execution.messages import BatchCancelOrders
from nautilus_trader.execution.messages import CancelAllOrders
from nautilus_trader.execution.messages import CancelOrder
from nautilus_trader.execution.messages import GenerateOrderStatusReport
from nautilus_trader.execution.messages import GenerateOrderStatusReports
from nautilus_trader.execution.messages import SubmitOrder
from nautilus_trader.execution.reports import OrderStatusReport
from nautilus_trader.execution.reports import PositionReadinessEnvelope
from nautilus_trader.execution.reports import PositionReadinessHealth
from nautilus_trader.execution.reports import PositionReadinessOutcome
from nautilus_trader.execution.reports import PositionReadinessRequest
from nautilus_trader.execution.reports import PositionReportProvenance
from nautilus_trader.execution.reports import PositionStatusReport
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.enums import OrderType
from nautilus_trader.model.enums import PositionSide
from nautilus_trader.model.enums import order_type_to_str
from nautilus_trader.model.enums import time_in_force_to_str
from nautilus_trader.model.identifiers import ClientOrderId
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.orders import Order


_CAPITAL_ENTRY_FIELDS = frozenset(
    {
        "classification",
        "request_id",
        "reservation_id",
        "approved_order_quantity",
        "approved_reservation_requirement",
        "owner_strategy_id",
        "owner_instance_id",
        "symbol",
        "position_side",
        "native_side",
        "claim_id",
        "lease_id",
        "lease_generation",
        "desired_leverage",
        "desired_margin_type",
        "recovery_required",
        "signed_config_readback",
    },
)
_CAPITAL_IDENTITY_FIELDS = (
    "request_id",
    "reservation_id",
    "owner_strategy_id",
    "owner_instance_id",
    "symbol",
    "position_side",
    "native_side",
    "claim_id",
    "lease_id",
)
_SYMBOL_CONFIG_MAX_AGE_NS = 30_000_000_000
_SIGNED_CONFIG_FUTURE_TOLERANCE_NS = 1_000_000_000
_UTC_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_SIGNED_CONFIG_READBACK_FIELDS = frozenset(
    {
        "signed_readback_at",
        "request_id",
        "reservation_id",
        "lease_id",
        "lease_generation",
        "owner_instance_id",
        "symbol",
        "desired_leverage",
        "desired_margin_type",
    },
)


def _datetime_to_epoch_ns(value: datetime) -> int:
    delta = value - _UTC_EPOCH
    return (
        (delta.days * 86_400 + delta.seconds) * 1_000_000
        + delta.microseconds
    ) * 1_000


class BinanceFuturesExecutionClient(BinanceCommonExecutionClient):
    """
    Provides an execution client for the Binance Futures exchange.

    Parameters
    ----------
    loop : asyncio.AbstractEventLoop
        The event loop for the client.
    client : BinanceHttpClient
        The Binance HTTP client.
    msgbus : MessageBus
        The message bus for the client.
    cache : Cache
        The cache for the client.
    clock : LiveClock
        The clock for the client.
    instrument_provider : BinanceFuturesInstrumentProvider
        The instrument provider.
    base_url_ws : str
        The base URL for the WebSocket client (unused, kept for backward compatibility).
    config : BinanceExecClientConfig
        The configuration for the client.
    account_type : BinanceAccountType, default 'USDT_FUTURES'
        The account type for the client.
    name : str, optional
        The custom client ID.
    environment : BinanceEnvironment
        The resolved Binance environment.
    api_key : str
        The Binance API key.
    api_secret : str
        The Binance API secret.

    """

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        client: BinanceHttpClient,
        msgbus: MessageBus,
        cache: Cache,
        clock: LiveClock,
        instrument_provider: BinanceFuturesInstrumentProvider,
        base_url_ws: str,
        config: BinanceExecClientConfig,
        account_type: BinanceAccountType = BinanceAccountType.USDT_FUTURES,
        name: str | None = None,
        *,
        environment: BinanceEnvironment,
        api_key: str,
        api_secret: str,
    ) -> None:
        PyCondition.is_true(
            account_type.is_futures,
            "account_type was not USDT_FUTURES or COIN_FUTURES",
        )

        # Futures HTTP API
        self._futures_http_account = BinanceFuturesAccountHttpAPI(client, clock, account_type)
        self._futures_http_market = BinanceFuturesMarketHttpAPI(client, account_type)

        # Futures enum parser
        self._futures_enum_parser = BinanceFuturesEnumParser()

        # Instantiate common base class
        super().__init__(
            loop=loop,
            client=client,
            account=self._futures_http_account,
            market=self._futures_http_market,
            enum_parser=self._futures_enum_parser,
            msgbus=msgbus,
            cache=cache,
            clock=clock,
            instrument_provider=instrument_provider,
            account_type=account_type,
            base_url_ws=base_url_ws,
            name=name,
            config=config,
            environment=environment,
            api_key=api_key,
            api_secret=api_secret,
        )

        # Register additional futures websocket user data event handlers
        self._futures_user_ws_handlers = {
            BinanceFuturesEventType.ACCOUNT_UPDATE: self._handle_account_update,
            BinanceFuturesEventType.ORDER_TRADE_UPDATE: self._handle_order_trade_update,
            BinanceFuturesEventType.MARGIN_CALL: self._handle_margin_call,
            BinanceFuturesEventType.ACCOUNT_CONFIG_UPDATE: self._handle_account_config_update,
            BinanceFuturesEventType.LISTEN_KEY_EXPIRED: self._handle_listen_key_expired,
            BinanceFuturesEventType.TRADE_LITE: self._handle_trade_lite,
            BinanceFuturesEventType.ALGO_UPDATE: self._handle_algo_update,
        }

        self._use_trade_lite = config.use_trade_lite
        if self._use_trade_lite:
            self._log.info("TRADE_LITE events will be used", LogColor.BLUE)

        self._leverages = config.futures_leverages
        self._margin_types = config.futures_margin_types
        self._default_margin_type = config.futures_default_margin_type
        # Cache of symbols known to already carry the desired margin type (avoids
        # repeated REST calls on the hot submit path). Populated at connect and on
        # first-touch. Values are the enum `.value` string (e.g. "ISOLATED"/"CROSSED").
        self._symbol_margin_types: dict[str, str] = {}
        self._symbol_leverages: dict[str, int] = {}
        self._symbol_config_cached_at_ns: int | None = None
        # Symbols that could NOT be switched (open position/order → -4048, or a venue
        # rejection). Never retried on the submit path; they stay on their current type
        # until truly flat+orderless (operator-gated migration, G0-C).
        self._margin_type_unable: set[str] = set()

        self._decoder_futures_user_msg = msgspec.json.Decoder(BinanceFuturesUserMsgData)
        self._decoder_futures_order_update = msgspec.json.Decoder(BinanceFuturesOrderUpdateMsg)
        self._decoder_futures_account_update = msgspec.json.Decoder(BinanceFuturesAccountUpdateMsg)
        self._decoder_futures_trade_lite = msgspec.json.Decoder(BinanceFuturesTradeLiteMsg)
        self._decoder_futures_algo_update = msgspec.json.Decoder(BinanceFuturesAlgoUpdateMsg)

    async def _update_account_state(self) -> None:
        account_info: BinanceFuturesAccountInfo = (
            await self._futures_http_account.query_futures_account_info(recv_window=str(5000))
        )
        if account_info.canTrade:
            self._log.info("Binance API key authenticated", LogColor.GREEN)
            self._log.info(f"API key {self._http_client.api_key_masked} has trading permissions")
        else:
            self._log.error("Binance API key does not have trading permissions")
        self.generate_account_state(
            balances=account_info.parse_to_account_balances(),
            margins=account_info.parse_to_margin_balances(),
            reported=True,
            ts_event=millis_to_nanos(account_info.updateTime),
            info={
                "total_wallet_balance": account_info.totalWalletBalance,
                "total_margin_balance": account_info.totalMarginBalance,
                "total_initial_margin": account_info.totalInitialMargin,
                "total_maint_margin": account_info.totalMaintMargin,
                "total_unrealized_profit": account_info.totalUnrealizedProfit,
                "total_cross_wallet_balance": account_info.totalCrossWalletBalance,
                "total_cross_unpnl": account_info.totalCrossUnPnl,
                "available_balance": account_info.availableBalance,
                "max_withdraw_amount": account_info.maxWithdrawAmount,
            },
        )

        await self._await_account_registered(log_registered=False)

        if self._capital_reservation_mode != "enforce" and self._leverages:
            async with TaskGroup() as tg:
                leverage_tasks = [
                    tg.create_task(self._futures_http_account.set_leverage(symbol, leverage))
                    for symbol, leverage in self._leverages.items()
                ]
            for task in leverage_tasks:
                res: BinanceFuturesLeverage = task.result()
                self._log.info(f"Set default leverage {res.symbol} {res.leverage}X")

        # Apply operator-pinned per-symbol margin overrides. Per-symbol, guarded, and
        # tolerant: one symbol's failure (e.g. -4048 open position) MUST NOT abort the
        # loop or account-state update (the previous unguarded TaskGroup re-raised an
        # ExceptionGroup on the first -4048, freezing connect). These take precedence
        # over `futures_default_margin_type`.
        if self._capital_reservation_mode != "enforce" and self._margin_types:
            for symbol, type_ in self._margin_types.items():
                await self._try_switch_margin_type(symbol, type_)

        # Initialize leverage for all symbols using symbolConfig endpoint
        # This ensures leverage is set correctly even for symbols without active positions
        account: MarginAccount = self.get_account()
        if self._capital_reservation_mode == "enforce":
            self._invalidate_symbol_config_cache()
        symbol_configs = await self._futures_http_account.query_futures_symbol_config()
        self._cache_signed_symbol_configs(symbol_configs)
        for config in symbol_configs:
            if config.leverage < 1:
                # A freshly reset Binance demo account reports zero for symbols
                # which do not yet have venue leverage configured. Zero is not a
                # valid MarginAccount leverage; retain Nautilus's 1x default.
                continue
            try:
                instrument_id: InstrumentId = self._get_cached_instrument_id(config.symbol)
                leverage = Decimal(config.leverage)
                account.set_leverage(instrument_id, leverage)
                self._log.debug(f"Set leverage {config.symbol} {leverage}X")
            except KeyError:
                # Symbol not loaded in instrument provider, skip
                continue

        # Enforce the account-wide default margin type (G0-A). `symbolConfig` returns
        # ONLY account-configured symbols, so this covers the currently-known universe;
        # brand-new symbols are covered before their first entry by the `_submit_order`
        # first-touch hook. Symbols with an open position cannot switch (-4048) and stay
        # on their current type until flat (operator-gated migration, G0-C).
        await self._enforce_default_margin_type(symbol_configs)

    def _cache_signed_symbol_configs(
        self,
        symbol_configs: list[BinanceFuturesSymbolConfig],
    ) -> None:
        if self._capital_reservation_mode == "enforce":
            refreshed_margin_types = {
                config.symbol: config.marginType.upper() for config in symbol_configs
            }
            refreshed_leverages = {config.symbol: config.leverage for config in symbol_configs}
            self._symbol_margin_types, self._symbol_leverages = (
                refreshed_margin_types,
                refreshed_leverages,
            )
        else:
            for config in symbol_configs:
                self._symbol_margin_types[config.symbol] = config.marginType.upper()
                self._symbol_leverages[config.symbol] = config.leverage
        self._symbol_config_cached_at_ns = self._clock.timestamp_ns()

    async def _enforce_default_margin_type(
        self,
        symbol_configs: list[BinanceFuturesSymbolConfig],
    ) -> None:
        if self._capital_reservation_mode == "enforce":
            return
        desired = self._default_margin_type
        if desired is None:
            return
        # Determine which symbols hold an open position (cannot switch → -4048). This call
        # MUST NOT be allowed to abort account-state update / connect (a raise here would
        # re-open the exact connect-freeze the guarded connect loop was written to close).
        # On failure, skip default enforcement this connect; it retries on the next connect
        # and via the submit-path first-touch.
        try:
            active_symbols: set[str] = await self._get_binance_active_position_symbols()
        except Exception as e:
            self._log.warning(
                f"Could not query active positions for default margin enforcement ({e!r}); "
                f"skipping this connect (retried on next connect / first order)",
            )
            return
        # Operator-pinned per-symbol overrides take precedence over the account-wide default.
        explicit_overrides = self._margin_types or {}
        remaining_cross: list[str] = []
        for config in symbol_configs:
            symbol = config.symbol
            if symbol in explicit_overrides:
                continue  # already applied above; the default must not flip it
            if config.marginType.upper() == desired.value:
                self._symbol_margin_types[symbol] = desired.value
                continue
            if symbol in active_symbols:
                # Open position → cannot switch now (-4048). Report for migration; do not
                # cache as "unable" so it retries at the next connect once flat.
                remaining_cross.append(symbol)
                continue
            await self._try_switch_margin_type(symbol, desired)
            if symbol not in self._symbol_margin_types:
                remaining_cross.append(symbol)
        if remaining_cross:
            self._log.warning(
                f"{len(remaining_cross)} futures symbol(s) NOT on default margin type "
                f"{desired.value} (open position/order or venue rejection); "
                f"will migrate when flat: {sorted(remaining_cross)}",
            )

    async def _try_switch_margin_type(
        self,
        symbol: str,
        desired: BinanceFuturesMarginType,
        *,
        cache_unable_on_error: bool = False,
    ) -> None:
        """
        Best-effort switch of `symbol` to the `desired` margin type.

        Fully guarded and bounded: never raises (except `CancelledError`, which is
        re-raised so a cancelled task is not silently continued), and bounded by a 3s
        timeout so a slow venue call cannot stall connect or the order-submit path.
        Updates the margin-type caches so the result is not recomputed.

        On error, `-4046` (already the desired type) is cached as done; `-4048` (open
        position/resting order) is cached as "unable" so the hot submit path never
        retries. Any other error is logged once; it is cached as "unable" only when
        `cache_unable_on_error` is set (submit path — avoids per-submit retries per R1
        H2), and left retryable otherwise (connect path — a transient blip should not
        permanently disable a symbol for the process).
        """
        if self._capital_reservation_mode == "enforce":
            self._log.warning(
                f"Refusing core margin-type mutation for {symbol} in capital enforce mode",
            )
            return

        try:
            await asyncio.wait_for(
                self._futures_http_account.set_margin_type(symbol, desired),
                timeout=3.0,
            )
            self._symbol_margin_types[symbol] = desired.value
            self._log.info(f"Set {symbol} margin type to {desired.value}", LogColor.BLUE)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            code = get_binance_error_code(e) if isinstance(e, BinanceError) else None
            if code == BinanceErrorCode.NO_NEED_TO_CHANGE_MARGIN_TYPE:
                # -4046: already the desired type.
                self._symbol_margin_types[symbol] = desired.value
            elif code in (
                BinanceErrorCode.THERE_EXISTS_QUANTITY,  # -4048: open position
                BinanceErrorCode.THERE_EXISTS_OPEN_ORDERS,  # -4047: resting order (e.g. stop)
            ):
                # Symbol is not flat + orderless → cannot switch now. Both codes map to the
                # same disposition: cache "unable" so the hot submit path never retries;
                # the symbol migrates when truly flat + orderless (operator-gated, G0-C).
                self._margin_type_unable.add(symbol)
                self._log.info(
                    f"Cannot set {symbol} margin type to {desired.value} now "
                    f"(open position or resting order); leaving current type until flat",
                )
            else:
                if cache_unable_on_error:
                    self._margin_type_unable.add(symbol)
                self._log.warning(
                    f"Could not set {symbol} margin type to {desired.value}: {e!r}",
                )

    async def _submit_order(self, command: SubmitOrder) -> None:
        # G0 first-touch: ensure the symbol carries the account-wide default margin type
        # before its first entry. `symbolConfig` at connect only covers already-configured
        # symbols, so this hook is the SOLE dynamic-universe coverage for brand-new symbols.
        # Fully guarded: a margin-set failure NEVER prevents the order from being submitted
        # (R1 C1 — a raised error would kill the submit task, silently losing the order).
        await self._ensure_default_margin_type_before_submit(command.order)
        await super()._submit_order(command)

    async def _ensure_default_margin_type_before_submit(self, order: Order) -> None:
        if self._capital_reservation_mode == "enforce":
            return
        desired = self._default_margin_type
        if desired is None:
            return
        # Normalize to the venue symbol (e.g. "ETHUSDT-PERP" → "ETHUSDT") so the cache key
        # and REST call match the connect-time path (symbolConfig / positionRisk) and what
        # Binance expects. Keying by the raw instrument symbol would miss every cache entry
        # and send an invalid symbol to `/fapi/v1/marginType`.
        symbol = str(BinanceSymbol(order.instrument_id.symbol.value))
        # Operator-pinned per-symbol override takes precedence over the account-wide default;
        # it was applied at connect and the default must not flip it.
        if self._margin_types and symbol in self._margin_types:
            return
        # Fast path (the common case after warmup): already known-correct or known-unable
        # → zero added cost, no REST call.
        if self._symbol_margin_types.get(symbol) == desired.value:
            return
        if symbol in self._margin_type_unable:
            return
        # Reduce-only (exit/stop) orders never trigger a switch: the symbol has a position,
        # so a switch would -4048. Just proceed to submit.
        if order.is_reduce_only:
            return
        # First-touch entry on an unknown/wrong symbol: one bounded, fully-guarded REST call
        # (cached so it never repeats). `_try_switch_margin_type` never raises here.
        await self._try_switch_margin_type(symbol, desired, cache_unable_on_error=True)

    def _is_venue_enforced_capital_reduction(
        self,
        order: Order,
        position_side: BinanceFuturesPositionSide | None,
    ) -> bool:
        return (
            not self._is_dual_side_position
            and position_side == BinanceFuturesPositionSide.BOTH
            and self._use_reduce_only
            and self._determine_reduce_only_str(order) == "True"
        )

    def _capital_reduction_group(
        self,
        order: Order,
        position_side: BinanceFuturesPositionSide | None,
        params: dict[str, object] | None,
    ) -> tuple[tuple[str, str, PositionSide], Decimal] | None:
        if position_side not in (
            BinanceFuturesPositionSide.LONG,
            BinanceFuturesPositionSide.SHORT,
        ):
            return None

        accounting = params.get("accounting") if isinstance(params, dict) else None
        classified_exit = (
            isinstance(accounting, dict)
            and accounting.get("classification") == "EXIT_REDUCE"
        )
        safety_exit = isinstance(order.tags, list) and "safety" in order.tags
        if not classified_exit and not safety_exit:
            return None

        if position_side == BinanceFuturesPositionSide.LONG:
            native_side = PositionSide.LONG
            reducing_order_side = OrderSide.SELL
        else:
            native_side = PositionSide.SHORT
            reducing_order_side = OrderSide.BUY
        if order.side != reducing_order_side:
            return None

        positions = self._cache.positions_open(
            instrument_id=order.instrument_id,
            strategy_id=order.strategy_id,
            side=native_side,
        )
        open_quantity = sum((Decimal(str(position.quantity)) for position in positions), Decimal(0))
        outstanding = self._capital_reduction_outstanding(order, native_side)
        if outstanding is None:
            return None
        key = (str(order.strategy_id), str(order.instrument_id), native_side)
        return key, max(open_quantity - outstanding, Decimal(0))

    def _capital_reduction_lock_key(
        self,
        order: Order,
        position_side: BinanceFuturesPositionSide | None,
        params: dict[str, object] | None,
    ) -> tuple[str, str, PositionSide] | None:
        if self._is_venue_enforced_capital_reduction(order, position_side):
            return None
        accounting = params.get("accounting") if isinstance(params, dict) else None
        classified_exit = (
            isinstance(accounting, dict)
            and accounting.get("classification") == "EXIT_REDUCE"
        )
        safety_exit = isinstance(order.tags, list) and "safety" in order.tags
        if not classified_exit and not safety_exit:
            return None
        if position_side == BinanceFuturesPositionSide.LONG and order.side == OrderSide.SELL:
            native_side = PositionSide.LONG
        elif position_side == BinanceFuturesPositionSide.SHORT and order.side == OrderSide.BUY:
            native_side = PositionSide.SHORT
        else:
            return None
        return str(order.strategy_id), str(order.instrument_id), native_side

    def _cached_order_native_side(self, order: Order) -> PositionSide | None:
        position_id = self._cache.position_id(order.client_order_id)
        if position_id is None:
            return None
        try:
            position_side = self._enum_parser.parse_position_id_to_binance_futures_position_side(
                position_id,
            )
        except (TypeError, ValueError):
            return None
        if position_side == BinanceFuturesPositionSide.LONG:
            return PositionSide.LONG
        if position_side == BinanceFuturesPositionSide.SHORT:
            return PositionSide.SHORT
        return None

    def _validate_capital_entry_identity(
        self,
        order: Order,
        position_side: BinanceFuturesPositionSide | None,
        accounting: dict[str, object],
    ) -> tuple[str | None, str]:
        identity_error = self._validate_capital_identity_fields(
            accounting,
            _CAPITAL_IDENTITY_FIELDS,
        )
        if identity_error:
            return identity_error, ""
        if accounting["recovery_required"] is not False:
            return "CAPITAL_RESERVATION_RECOVERY_REQUIRED", ""
        if accounting["owner_strategy_id"] != str(order.strategy_id):
            return "CAPITAL_RESERVATION_OWNER_STRATEGY_MISMATCH", ""

        symbol = str(BinanceSymbol(order.instrument_id.symbol.value))
        if accounting["symbol"] != symbol:
            return "CAPITAL_RESERVATION_SYMBOL_MISMATCH", ""
        if accounting["position_side"] != getattr(position_side, "value", None):
            return "CAPITAL_RESERVATION_POSITION_SIDE_MISMATCH", ""
        expected_native_side = "BUY" if order.side == OrderSide.BUY else "SELL"
        if accounting["native_side"] != expected_native_side:
            return "CAPITAL_RESERVATION_NATIVE_SIDE_MISMATCH", ""
        if (
            position_side == BinanceFuturesPositionSide.LONG
            and order.side != OrderSide.BUY
        ) or (
            position_side == BinanceFuturesPositionSide.SHORT
            and order.side != OrderSide.SELL
        ):
            return "CAPITAL_RESERVATION_NATIVE_SIDE_MISMATCH", ""
        return None, symbol

    def _validate_capital_entry_amounts(
        self,
        order: Order,
        accounting: dict[str, object],
    ) -> str | None:
        approved_quantity = self._capital_decimal(accounting["approved_order_quantity"])
        if approved_quantity is None or approved_quantity != Decimal(str(order.quantity)):
            return "CAPITAL_RESERVATION_ORDER_QUANTITY_MISMATCH"
        if self._capital_decimal(accounting["approved_reservation_requirement"]) is None:
            return "CAPITAL_RESERVATION_INVALID_RESERVATION_REQUIREMENT"

        generation = accounting["lease_generation"]
        if (
            isinstance(generation, bool)
            or not isinstance(generation, int)
            or not 1 <= generation <= _CAPITAL_PG_BIGINT_MAX
        ):
            return "CAPITAL_RESERVATION_INVALID_LEASE_GENERATION"
        desired_leverage = accounting["desired_leverage"]
        if (
            isinstance(desired_leverage, bool)
            or not isinstance(desired_leverage, int)
            or desired_leverage < 1
        ):
            return "CAPITAL_RESERVATION_INVALID_LEVERAGE"
        if accounting["desired_margin_type"] not in ("CROSSED", "ISOLATED"):
            return "CAPITAL_RESERVATION_INVALID_MARGIN_TYPE"
        return None

    def _validate_capital_entry_config(
        self,
        symbol: str,
        accounting: dict[str, object],
    ) -> str | None:
        readback = accounting["signed_config_readback"]
        if not isinstance(readback, dict) or set(readback) != _SIGNED_CONFIG_READBACK_FIELDS:
            return "CAPITAL_RESERVATION_SIGNED_READBACK_STRUCTURE"
        for field in (
            "request_id",
            "reservation_id",
            "lease_id",
            "lease_generation",
            "owner_instance_id",
            "symbol",
            "desired_leverage",
            "desired_margin_type",
        ):
            if readback[field] != accounting[field]:
                return "CAPITAL_RESERVATION_READBACK_BINDING_MISMATCH"

        raw_readback_at = readback["signed_readback_at"]
        if not isinstance(raw_readback_at, str):
            return "CAPITAL_RESERVATION_INVALID_SIGNED_READBACK"
        try:
            readback_at = datetime.strptime(
                raw_readback_at,
                "%Y-%m-%dT%H:%M:%S.%fZ",
            ).replace(tzinfo=UTC)
        except ValueError:
            return "CAPITAL_RESERVATION_INVALID_SIGNED_READBACK"
        if (
            readback_at.isoformat(timespec="microseconds").replace("+00:00", "Z")
            != raw_readback_at
        ):
            return "CAPITAL_RESERVATION_INVALID_SIGNED_READBACK"

        now_ns = self._clock.timestamp_ns()
        readback_at_ns = _datetime_to_epoch_ns(readback_at)
        readback_age_ns = now_ns - readback_at_ns
        if readback_age_ns > _SYMBOL_CONFIG_MAX_AGE_NS:
            return "CAPITAL_RESERVATION_SIGNED_READBACK_STALE"
        if readback_age_ns < -_SIGNED_CONFIG_FUTURE_TOLERANCE_NS:
            return "CAPITAL_RESERVATION_SIGNED_READBACK_FUTURE"

        cached_leverage = self._symbol_leverages.get(symbol)
        cached_margin_type = self._symbol_margin_types.get(symbol)
        cached_at_ns = self._symbol_config_cached_at_ns
        if (
            cached_at_ns is not None
            and -1_000_000_000
            <= now_ns - cached_at_ns
            <= _SYMBOL_CONFIG_MAX_AGE_NS
            and cached_at_ns >= readback_at_ns
            and (
                cached_leverage != accounting["desired_leverage"]
                or cached_margin_type != accounting["desired_margin_type"]
            )
        ):
            return "CAPITAL_RESERVATION_NEWER_CONFIG_MISMATCH"
        return None

    def _validate_capital_reservation_order(
        self,
        order: Order,
        position_side: BinanceFuturesPositionSide | None,
        params: dict[str, object] | None,
    ) -> str | None:
        if self._is_proven_capital_reduction(order, position_side, params):
            return None

        accounting = params.get("accounting") if isinstance(params, dict) else None
        if not isinstance(accounting, dict):
            return "CAPITAL_RESERVATION_UNCLASSIFIED_ORDER"
        if accounting.get("classification") != "ENTRY_INCREASE":
            return "CAPITAL_RESERVATION_UNCLASSIFIED_ORDER"

        missing = _CAPITAL_ENTRY_FIELDS.difference(accounting)
        if missing:
            return f"CAPITAL_RESERVATION_MISSING_{sorted(missing)[0].upper()}"
        unexpected = set(accounting).difference(_CAPITAL_ENTRY_FIELDS)
        if unexpected:
            return "CAPITAL_RESERVATION_ENVELOPE_STRUCTURE"
        identity_error, symbol = self._validate_capital_entry_identity(
            order,
            position_side,
            accounting,
        )
        if identity_error:
            return identity_error
        amounts_error = self._validate_capital_entry_amounts(order, accounting)
        if amounts_error:
            return amounts_error
        return self._validate_capital_entry_config(symbol, accounting)

    async def _init_dual_side_position(self) -> None:
        binance_futures_dual_side_position: BinanceFuturesDualSidePosition = (
            await self._futures_http_account.query_futures_hedge_mode()
        )
        # "true": Hedge Mode; "false": One-way Mode
        self._is_dual_side_position = binance_futures_dual_side_position.dualSidePosition
        if self._is_dual_side_position:
            PyCondition.is_false(
                self._use_reduce_only,
                "Cannot use `reduce_only` with Binance Hedge Mode",
            )
        self._log.info(f"Dual side position: {self._is_dual_side_position}", LogColor.BLUE)

    async def _get_binance_position_status_reports(
        self,
        symbol: str | None = None,
    ) -> list[PositionStatusReport]:
        reports: list[PositionStatusReport] = []
        # Check Binance for all active positions
        binance_positions: list[BinanceFuturesPositionRisk]
        binance_positions = await self._futures_http_account.query_futures_position_risk(symbol)
        for position in binance_positions:
            if Decimal(position.positionAmt) == 0:
                continue  # Flat position
            report = position.parse_to_position_status_report(
                account_id=self.account_id,
                instrument_id=self._get_cached_instrument_id(position.symbol),
                report_id=UUID4(),
                enum_parser=self._futures_enum_parser,
                ts_init=self._clock.timestamp_ns(),
            )
            self._log.debug(f"Received {report}")
            reports.append(report)
        return reports

    async def generate_position_readiness(
        self,
        request: PositionReadinessRequest,
    ) -> PositionReadinessEnvelope:
        """Return only native Futures reports with a freshly verified position mode."""
        if request.client_id != self.id:
            raise ValueError("Position readiness request client did not match this client")
        if request.account_id != self.account_id:
            raise ValueError("Position readiness request account did not match this client")

        try:
            mode_response = await self._futures_http_account.query_futures_hedge_mode()
            mode_timestamp_ns = self._clock.timestamp_ns()
            symbol = request.instrument_id.symbol.value
            reports = await self._get_binance_position_status_reports(symbol)
        except Exception as exc:
            self._log.exception("Position readiness adapter request failed", exc)
            return PositionReadinessEnvelope(
                request=request,
                outcome=PositionReadinessOutcome.FAILED,
                health=PositionReadinessHealth.DEGRADED,
                position_mode="UNKNOWN",
                mode_source_timestamp_ns=None,
                mode_source_generation=None,
                completed_at_ns=self._clock.timestamp_ns(),
                detail="position_readiness_adapter_failed",
            )

        position_mode = "HEDGING" if mode_response.dualSidePosition else "ONE_WAY"
        common = {
            "request": request,
            "health": PositionReadinessHealth.HEALTHY,
            "position_mode": position_mode,
            "mode_source_timestamp_ns": mode_timestamp_ns,
            "mode_source_generation": request.generation,
            "completed_at_ns": self._clock.timestamp_ns(),
        }
        if not reports:
            return PositionReadinessEnvelope(
                outcome=PositionReadinessOutcome.COMPLETE_EMPTY,
                **common,
            )
        return PositionReadinessEnvelope(
            outcome=PositionReadinessOutcome.COMPLETE,
            raw_reports=tuple(reports),
            report_provenance=(PositionReportProvenance.NATIVE,) * len(reports),
            **common,
        )

    async def _get_binance_active_position_symbols(
        self,
        symbol: str | None = None,
    ) -> set[str]:
        # Check Binance for all active positions
        active_symbols: set[str] = set()
        binance_positions: list[BinanceFuturesPositionRisk]
        binance_positions = await self._futures_http_account.query_futures_position_risk(symbol)
        for position in binance_positions:
            if Decimal(position.positionAmt) == 0:
                continue  # Flat position
            # Add active symbol
            active_symbols.add(position.symbol)
        return active_symbols

    async def generate_order_status_report(
        self,
        command: GenerateOrderStatusReport,
    ) -> OrderStatusReport | None:
        report = await super().generate_order_status_report(command)
        if report is not None:
            return report

        client_order_id = command.client_order_id.value if command.client_order_id else None
        venue_order_id = int(command.venue_order_id.value) if command.venue_order_id else None

        if client_order_id is None and venue_order_id is None:
            return None

        try:
            algo_order = await self._futures_http_account.query_algo_order(
                algo_id=venue_order_id,
                client_algo_id=client_order_id,
            )
        except BinanceError as e:
            self._log.debug(f"Algo order query also failed: {e.message}")
            return None

        if algo_order is None:
            return None

        try:
            report = algo_order.parse_to_order_status_report(
                account_id=self.account_id,
                instrument_id=self._get_cached_instrument_id(algo_order.symbol),
                report_id=UUID4(),
                enum_parser=self._futures_enum_parser,
                ts_init=self._clock.timestamp_ns(),
            )
        except ValueError as e:
            self._log.warning(f"Cannot parse algo order: {e}")
            return None

        self._log.debug(f"Received algo {report}")
        return report

    async def generate_order_status_reports(
        self,
        command: GenerateOrderStatusReports,
    ) -> list[OrderStatusReport]:
        reports = await super().generate_order_status_reports(command)
        report_health = reports.report_health
        if report_health["status"] == "FAILED":
            return reports

        # Reuses cached result from base class call above
        symbol = command.instrument_id.symbol.value if command.instrument_id is not None else None
        try:
            active_symbols, _ = await self._build_active_symbols(symbol)
        except (BinanceError, msgspec.DecodeError) as e:
            self._log.warning(f"Cannot discover algo OrderStatusReports: {e}")
            return _mark_reconciliation_reports_failed(reports, [], e)
        active_symbols = set(_normalize_reconciliation_symbols(active_symbols))

        start_ms = secs_to_millis(command.start.timestamp()) if command.start else None
        end_ms = secs_to_millis(command.end.timestamp()) if command.end else None

        try:
            algo_reports = await self._generate_algo_order_status_reports(
                symbol=symbol,
                active_symbols=active_symbols,
                open_only=command.open_only,
                start_ms=start_ms,
                end_ms=end_ms,
            )
            if hasattr(algo_reports, "report_health"):
                _merge_reconciliation_report_health(reports, algo_reports)
            reports.extend(algo_reports)
        except (BinanceError, msgspec.DecodeError) as e:
            self._log.warning(f"Cannot generate algo OrderStatusReports: {e}")
            return _mark_reconciliation_reports_failed(
                reports,
                list(active_symbols),
                e,
            )
        finally:
            self._active_symbols_cache = None

        return reports

    async def _generate_algo_order_status_reports(
        self,
        symbol: str | None,
        active_symbols: set[str],
        open_only: bool,
        start_ms: int | None,
        end_ms: int | None,
    ) -> list[OrderStatusReport]:
        algo_orders, seen_algo_ids = await self._fetch_algo_orders(symbol)
        self._log.debug(f"Fetched {len(algo_orders)} open algo orders")

        # For historical mode, also fetch from allAlgoOrders (limited to 7 days by Binance)
        affected_errors: dict[str, BaseException] = {}
        if not open_only:
            for active_symbol in sorted(active_symbols):
                try:
                    response = await self._futures_http_account.query_all_algo_orders(
                        symbol=active_symbol,
                        start_time=start_ms,
                        end_time=end_ms,
                        limit=1000,
                    )
                except (BinanceError, msgspec.DecodeError) as e:
                    affected_errors[active_symbol] = e
                    self._log.warning(
                        f"Skipping historical algo orders for {active_symbol}: {e}; "
                        "continuing reconciliation for remaining symbols",
                    )
                    continue
                # Deduplicate - open orders may appear in both endpoints
                for order in response:
                    if order.algoId not in seen_algo_ids:
                        algo_orders.append(order)
                        seen_algo_ids.add(order.algoId)
            self._log.debug(f"Total {len(algo_orders)} algo orders after historical merge")

        reports: list[OrderStatusReport] = []
        for algo_order in algo_orders:
            report = self._parse_algo_order_report(algo_order, start_ms, end_ms)
            if report is not None:
                reports.append(report)

        return _ReconciliationReports(
            reports,
            _normalize_reconciliation_symbols(active_symbols),
            affected_errors,
        )

    async def _fetch_algo_orders(
        self,
        symbol: str | None,
    ) -> tuple[list[BinanceFuturesAlgoOrder], set[int]]:
        algo_orders: list[BinanceFuturesAlgoOrder] = []
        seen_algo_ids: set[int] = set()

        # The openAlgoOrders endpoint has no time limit, unlike allAlgoOrders (7-day limit)
        open_orders = await self._futures_http_account.query_open_algo_orders(symbol)
        for order in open_orders:
            algo_orders.append(order)
            seen_algo_ids.add(order.algoId)

        return algo_orders, seen_algo_ids

    def _parse_algo_order_report(
        self,
        algo_order: BinanceFuturesAlgoOrder,
        start_ms: int | None,
        end_ms: int | None,
    ) -> OrderStatusReport | None:
        if start_ms is not None and algo_order.createTime < start_ms:
            return None
        if end_ms is not None and algo_order.createTime > end_ms:
            return None

        # Skip triggered algo orders - the regular orders API provides accurate
        # fill data for these
        if algo_order.actualOrderId:
            if algo_order.clientAlgoId:
                self._triggered_algo_order_ids.add(ClientOrderId(algo_order.clientAlgoId))
            self._log.debug(
                f"Skipping triggered algo order {algo_order.clientAlgoId} "
                f"(actualOrderId={algo_order.actualOrderId}) - using regular order data",
            )
            return None

        try:
            report = algo_order.parse_to_order_status_report(
                account_id=self.account_id,
                instrument_id=self._get_cached_instrument_id(algo_order.symbol),
                report_id=UUID4(),
                enum_parser=self._futures_enum_parser,
                ts_init=self._clock.timestamp_ns(),
            )
        except ValueError as e:
            self._log.warning(f"Skipping algo order during reconciliation: {e}")
            return None

        self._log.debug(f"Received algo {report}")
        return report

    def _check_order_validity(self, order: Order) -> str | None:
        # Check order type valid
        if order.order_type not in self._futures_enum_parser.futures_valid_order_types:
            valid_types = [
                order_type_to_str(t) for t in self._futures_enum_parser.futures_valid_order_types
            ]
            return (
                f"UNSUPPORTED_ORDER_TYPE: {order_type_to_str(order.order_type)} "
                f"not supported for FUTURES accounts (valid: {valid_types})"
            )

        # Check time in force valid
        if order.time_in_force not in self._futures_enum_parser.futures_valid_time_in_force:
            valid_tifs = [
                time_in_force_to_str(t)
                for t in self._futures_enum_parser.futures_valid_time_in_force
            ]
            return (
                f"UNSUPPORTED_TIME_IN_FORCE: {time_in_force_to_str(order.time_in_force)} "
                f"not supported for FUTURES accounts (valid: {valid_tifs})"
            )

        # Check post-only
        if order.is_post_only and order.order_type != OrderType.LIMIT:
            return (
                f"UNSUPPORTED_POST_ONLY: {order_type_to_str(order.order_type)} post_only order "
                "not supported (only LIMIT post_only orders supported for FUTURES accounts)"
            )

        return None

    async def _batch_cancel_orders(self, command: BatchCancelOrders) -> None:
        valid_cancels = self._filter_valid_cancels(command.cancels)
        if not valid_cancels:
            self._log.info("No valid orders to cancel in batch")
            return

        successful_cancels, failed_cancels = await self._process_cancel_batches(
            valid_cancels,
            command.instrument_id.symbol.value,
        )

        self._log.info(
            f"Batch cancel completed: {len(successful_cancels)} successful, "
            f"{len(failed_cancels)} failed out of {len(valid_cancels)} valid orders",
        )

    async def _cancel_orders_for_strategy(
        self,
        orders: list[Order],
        command: CancelAllOrders,
    ) -> None:
        if not orders:
            return

        # Split into algo orders (need individual cancel) vs regular orders (can batch)
        algo_orders: list[Order] = []
        regular_orders: list[Order] = []

        for order in orders:
            if order.order_type in BINANCE_FUTURES_ALGO_ORDER_TYPES:
                # Triggered algo orders become regular orders
                if order.client_order_id in self._triggered_algo_order_ids:
                    regular_orders.append(order)
                else:
                    algo_orders.append(order)
            else:
                regular_orders.append(order)

        # Algo orders must use individual cancel (routes to algo endpoint via _cancel_order_single)
        if algo_orders:
            await self._cancel_orders_individual(algo_orders)

        if regular_orders:
            cancels = [
                CancelOrder(
                    trader_id=command.trader_id,
                    strategy_id=command.strategy_id,
                    instrument_id=order.instrument_id,
                    client_order_id=order.client_order_id,
                    venue_order_id=order.venue_order_id,
                    command_id=UUID4(),
                    ts_init=command.ts_init,
                )
                for order in regular_orders
            ]

            valid_cancels = self._filter_valid_cancels(cancels)
            if valid_cancels:
                successful_cancels, failed_cancels = await self._process_cancel_batches(
                    valid_cancels,
                    command.instrument_id.symbol.value,
                )
                self._log.info(
                    f"Strategy cancel completed: {len(successful_cancels)} successful, "
                    f"{len(failed_cancels)} failed out of {len(valid_cancels)} valid orders",
                )

    def _filter_valid_cancels(self, cancels: list[CancelOrder]) -> list[CancelOrder]:
        # Filter out orders that are already closed or not found
        valid_cancels = []
        for cancel in cancels:
            order = self._cache.order(cancel.client_order_id)
            if order is None:
                # Note: Following single cancel behavior - log error but don't emit cancel rejected event
                # for orders not found in cache (may have been cancelled/filled via other means)
                self._log.error(f"{cancel.client_order_id!r} not found to cancel")
                continue

            if order.is_closed:
                self._log.warning(
                    f"BatchCancelOrders command for {cancel.client_order_id!r} when order already {order.status_string()} "
                    "(will not send to exchange)",
                )
                continue

            valid_cancels.append(cancel)
        return valid_cancels

    async def _process_cancel_batches(
        self,
        valid_cancels: list[CancelOrder],
        symbol: str,
    ) -> tuple[list[CancelOrder], list[CancelOrder]]:
        # Process cancel orders in batches of 10 (Binance API limit)
        batch_size = 10
        batches = [
            valid_cancels[i : i + batch_size] for i in range(0, len(valid_cancels), batch_size)
        ]

        # Process all batches concurrently for better latency
        batch_results = await asyncio.gather(
            *[self._cancel_order_batch(batch, symbol) for batch in batches],
            return_exceptions=True,
        )

        successful_cancels: list[CancelOrder] = []
        failed_cancels: list[CancelOrder] = []

        for result in batch_results:
            if isinstance(result, Exception):
                # If a batch failed with an exception, treat all orders in that batch as failed
                # This shouldn't normally happen as exceptions are handled in _cancel_order_batch
                self._log.error(f"Unexpected batch processing exception: {result}")
                continue

            success, failure = result  # type: ignore[misc]
            successful_cancels.extend(success)
            failed_cancels.extend(failure)

        return successful_cancels, failed_cancels

    async def _cancel_order_batch(
        self,
        batch: list[CancelOrder],
        symbol: str,
    ) -> tuple[list[CancelOrder], list[CancelOrder]]:
        batch_client_order_ids = [c.client_order_id.value for c in batch]
        self._log.debug(
            f"Attempting to cancel batch of {len(batch)} orders: {batch_client_order_ids}",
        )

        retry_manager = await self._retry_manager_pool.acquire()
        try:
            await retry_manager.run(
                "cancel_multiple_orders",
                batch_client_order_ids,
                self._futures_http_account.cancel_multiple_orders,
                symbol=symbol,
                client_order_ids=batch_client_order_ids,
            )

            if retry_manager.result:
                self._log.debug(f"Successfully cancelled batch: {batch_client_order_ids}")
                return batch, []
            else:
                self._log.error(
                    f"Failed to cancel batch: {batch_client_order_ids}, reason: {retry_manager.message}",
                )
                self._generate_cancel_rejected_events(batch, retry_manager.message)
                return [], batch

        except BinanceError as e:
            error_code = BinanceErrorCode(int(e.message["code"]))
            if error_code == BinanceErrorCode.CANCEL_REJECTED:
                self._log.warning(f"Cancel batch rejected: {e.message}")
            else:
                self._log.exception(f"Cannot cancel batch of orders: {e.message}", e)

            self._generate_cancel_rejected_events(batch, f"Batch cancel failed: {e.message}")
            return [], batch
        finally:
            await self._retry_manager_pool.release(retry_manager)

    def _generate_cancel_rejected_events(self, cancels: list[CancelOrder], reason: str) -> None:
        for cancel in cancels:
            self.generate_order_cancel_rejected(
                cancel.strategy_id,
                cancel.instrument_id,
                cancel.client_order_id,
                cancel.venue_order_id,
                reason,
                self._clock.timestamp_ns(),
            )

    def _handle_user_ws_message(self, raw: bytes) -> None:
        try:
            msg = self._decoder_futures_user_msg.decode(raw)
            self._futures_user_ws_handlers[msg.e](raw)
        except Exception as e:
            self._log.exception(f"Error on handling {raw!r}", e)

    def _handle_account_update(self, raw: bytes) -> None:
        account_update = self._decoder_futures_account_update.decode(raw)
        account_update.handle_account_update(self)

    def _handle_order_trade_update(self, raw: bytes) -> None:
        order_update = self._decoder_futures_order_update.decode(raw)
        if not (self._use_trade_lite and order_update.o.x == BinanceExecutionType.TRADE):
            order_update.o.handle_order_trade_update(self)

    def _handle_margin_call(self, raw: bytes) -> None:
        self._log.warning("MARGIN CALL received")  # Implement

    def _handle_account_config_update(self, raw: bytes) -> None:
        if self._capital_reservation_mode == "enforce":
            self._invalidate_symbol_config_cache()
        self._log.info("Account config updated", LogColor.BLUE)  # Implement

    def _invalidate_symbol_config_cache(self) -> None:
        self._symbol_margin_types, self._symbol_leverages = {}, {}
        self._symbol_config_cached_at_ns = None

    def _handle_listen_key_expired(self, raw: bytes) -> None:
        self._log.warning("Listen key expired")

    def _handle_trade_lite(self, raw: bytes) -> None:
        trade_lite = self._decoder_futures_trade_lite.decode(raw)
        if not self._use_trade_lite:
            self._log.debug(
                "TradeLite event received but not enabled in config",
            )
            return
        order_data = trade_lite.to_order_data()
        order_data.handle_order_trade_update(self)

    def _handle_algo_update(self, raw: bytes) -> None:
        algo_update = self._decoder_futures_algo_update.decode(raw)
        order_data = algo_update.o
        self._log.debug(
            f"ALGO_UPDATE received: caid={order_data.caid}, aid={order_data.aid}, "
            f"status={order_data.X}, symbol={order_data.s}",
        )
        ts_event = millis_to_nanos(algo_update.T)
        order_data.handle_algo_update(self, ts_event)
