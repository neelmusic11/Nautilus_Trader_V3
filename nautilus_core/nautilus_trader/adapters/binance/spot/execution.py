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
from decimal import Decimal

import msgspec

from nautilus_trader.adapters.binance.common.enums import BinanceAccountType
from nautilus_trader.adapters.binance.common.enums import BinanceEnvironment
from nautilus_trader.adapters.binance.config import BinanceExecClientConfig
from nautilus_trader.adapters.binance.execution import BinanceCommonExecutionClient
from nautilus_trader.adapters.binance.http.client import BinanceHttpClient
from nautilus_trader.adapters.binance.spot.enums import BinanceSpotEnumParser
from nautilus_trader.adapters.binance.spot.enums import BinanceSpotEventType
from nautilus_trader.adapters.binance.spot.http.account import BinanceSpotAccountHttpAPI
from nautilus_trader.adapters.binance.spot.http.market import BinanceSpotMarketHttpAPI
from nautilus_trader.adapters.binance.spot.providers import BinanceSpotInstrumentProvider
from nautilus_trader.adapters.binance.spot.schemas.account import BinanceSpotAccountInfo
from nautilus_trader.adapters.binance.spot.schemas.user import BinanceSpotAccountUpdateMsg
from nautilus_trader.adapters.binance.spot.schemas.user import BinanceSpotOrderUpdateData
from nautilus_trader.adapters.binance.spot.schemas.user import BinanceSpotUserMsgData
from nautilus_trader.cache.cache import Cache
from nautilus_trader.common.component import LiveClock
from nautilus_trader.common.component import MessageBus
from nautilus_trader.common.enums import LogColor
from nautilus_trader.core.correctness import PyCondition
from nautilus_trader.core.datetime import millis_to_nanos
from nautilus_trader.core.uuid import UUID4
from nautilus_trader.execution.messages import BatchCancelOrders
from nautilus_trader.execution.reports import PositionStatusReport
from nautilus_trader.model.enums import OrderType
from nautilus_trader.model.enums import PositionSide
from nautilus_trader.model.enums import order_type_to_str
from nautilus_trader.model.enums import time_in_force_to_str
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Quantity
from nautilus_trader.model.orders import Order


_SPOT_REPORT_QUOTE_PRIORITY = {
    "USDT": 0,
    "USDC": 1,
    "BUSD": 2,
    "FDUSD": 3,
    "TUSD": 4,
    "USDP": 5,
    "USD": 6,
    "BTC": 20,
    "ETH": 21,
    "BNB": 22,
}

# Base currencies that are cash, not positions. PositionStatusReports must
# never be emitted for these — emitting them caused the 2026-04-30 production
# incident where USDC=5000 and USDTUSD=3338 were adopted as positions on
# ns4dca_ctl_binance_nt. See PATCHES.md.
_STABLECOIN_BASE_CURRENCIES: frozenset[str] = frozenset({
    "USDC", "USDT", "BUSD", "FDUSD", "DAI", "TUSD", "USDP", "USD",
})


class BinanceSpotExecutionClient(BinanceCommonExecutionClient):
    """
    Provides an execution client for the Binance Spot/Margin exchange.

    Parameters
    ----------
    loop : asyncio.AbstractEventLoop
        The event loop for the client.
    client : BinanceHttpClient
        The binance HTTP client.
    msgbus : MessageBus
        The message bus for the client.
    cache : Cache
        The cache for the client.
    clock : LiveClock
        The clock for the client.
    instrument_provider : BinanceSpotInstrumentProvider
        The instrument provider.
    base_url_ws : str
        The base URL for the WebSocket client (unused, kept for backward compatibility).
    config : BinanceExecClientConfig
        The configuration for the client.
    account_type : BinanceAccountType, default 'SPOT'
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
        instrument_provider: BinanceSpotInstrumentProvider,
        base_url_ws: str,
        config: BinanceExecClientConfig,
        account_type: BinanceAccountType = BinanceAccountType.SPOT,
        name: str | None = None,
        *,
        environment: BinanceEnvironment,
        api_key: str,
        api_secret: str,
    ) -> None:
        PyCondition.is_true(
            account_type.is_spot_or_margin,
            "account_type was not SPOT, MARGIN or ISOLATED_MARGIN",
        )

        # Spot HTTP API
        self._spot_http_account = BinanceSpotAccountHttpAPI(client, clock, account_type)
        self._spot_http_market = BinanceSpotMarketHttpAPI(client, account_type)

        # Spot enum parser
        self._spot_enum_parser = BinanceSpotEnumParser()

        # Instantiate common base class
        super().__init__(
            loop=loop,
            client=client,
            account=self._spot_http_account,
            market=self._spot_http_market,
            enum_parser=self._spot_enum_parser,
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

        # Register spot websocket user data event handlers
        self._spot_user_ws_handlers = {
            BinanceSpotEventType.outboundAccountPosition: self._handle_account_update,
            BinanceSpotEventType.executionReport: self._handle_execution_report,
            BinanceSpotEventType.listStatus: self._handle_list_status,
            BinanceSpotEventType.balanceUpdate: self._handle_balance_update,
            BinanceSpotEventType.listenKeyExpired: self._handle_listen_key_expired,
        }

        self._decoder_spot_user_msg = msgspec.json.Decoder(BinanceSpotUserMsgData)
        self._decoder_spot_order_update = msgspec.json.Decoder(BinanceSpotOrderUpdateData)
        self._decoder_spot_account_update = msgspec.json.Decoder(BinanceSpotAccountUpdateMsg)

    async def _update_account_state(self) -> None:
        account_info: BinanceSpotAccountInfo = (
            await self._spot_http_account.query_spot_account_info(
                recv_window=str(5000),
            )
        )
        if account_info.canTrade:
            self._log.info("Binance API key authenticated.", LogColor.GREEN)
            self._log.info(f"API key {self._http_client.api_key_masked} has trading permissions")
        else:
            self._log.error("Binance API key does not have trading permissions")
        self.generate_account_state(
            balances=account_info.parse_to_account_balances(),
            margins=[],
            reported=True,
            ts_event=millis_to_nanos(account_info.updateTime),
        )

    async def _init_dual_side_position(self) -> None:
        self._is_dual_side_position = False
        self._log.info(f"Dual side position: {self._is_dual_side_position}", LogColor.BLUE)

    async def _get_binance_position_status_reports(
        self,
        symbol: str | None = None,
    ) -> list[PositionStatusReport]:
        if not self._binance_account_type.is_spot:
            return []

        if symbol:
            instrument_id = self._get_cached_instrument_id(symbol)
            if instrument_id is None:
                return []
            return await self._generate_spot_position_reports_from_wallet(instrument_id)
        return await self._generate_spot_position_reports_from_wallet(None)

    async def _get_binance_active_position_symbols(
        self,
        symbol: str | None = None,
    ) -> set[str]:
        reports = await self._get_binance_position_status_reports(symbol=symbol)
        return {report.instrument_id.symbol.value for report in reports if report.signed_decimal_qty != 0}

    async def _generate_spot_position_reports_from_wallet(
        self,
        instrument_id: InstrumentId | None = None,
    ) -> list[PositionStatusReport]:
        account_info: BinanceSpotAccountInfo = await self._spot_http_account.query_spot_account_info(
            recv_window=str(5000),
        )
        wallet_by_currency = self._wallet_balances_by_currency(account_info)

        if instrument_id is not None:
            instrument = self._cache.instrument(instrument_id)
            if instrument is None:
                # Instrument not in cache — return empty list (consistent with the
                # symbol-scoped early-return at lines 202-206). Strategies querying
                # for an unknown instrument get [] rather than a raise.
                return []
            if not isinstance(instrument, CurrencyPair):
                return []

            return [
                self._build_spot_position_report_from_wallet_balance(
                    instrument=instrument,
                    wallet_balance=wallet_by_currency.get(instrument.base_currency.code, Decimal(0)),
                ),
            ]

        reports: list[PositionStatusReport] = []
        for instrument in self._candidate_spot_report_instruments():
            wallet_balance = wallet_by_currency.get(instrument.base_currency.code, Decimal(0))
            if wallet_balance == 0:
                continue

            reports.append(
                self._build_spot_position_report_from_wallet_balance(
                    instrument=instrument,
                    wallet_balance=wallet_balance,
                ),
            )

        return reports

    def _wallet_balances_by_currency(
        self,
        account_info: BinanceSpotAccountInfo,
    ) -> dict[str, Decimal]:
        wallet_by_currency: dict[str, Decimal] = {}
        for balance in account_info.balances:
            if balance.asset in _STABLECOIN_BASE_CURRENCIES:
                continue
            total = Decimal(balance.free or "0") + Decimal(balance.locked or "0")
            if total == 0:
                continue
            wallet_by_currency[balance.asset] = wallet_by_currency.get(balance.asset, Decimal(0)) + total
        return wallet_by_currency

    def _candidate_spot_report_instruments(self) -> list[CurrencyPair]:
        # NOTE: When a base currency has multiple matching pairs (e.g., BTC/USDT,
        # BTC/USDC), we deterministically pick the highest-priority one rather
        # than fail closed. Failing closed would break SPOT reconciliation for
        # every user since most bases have multiple pairs. The active-flag sort
        # upgrades a cached position's instrument above the priority list, so
        # legitimate open positions are preserved. See PATCHES.md "Stablecoin
        # filter" section + 2026-04-30 incident analysis.
        grouped: dict[str, list[CurrencyPair]] = {}

        for instrument in self._instrument_provider.get_all().values():
            if not isinstance(instrument, CurrencyPair):
                continue

            base_code = instrument.base_currency.code
            if base_code in _STABLECOIN_BASE_CURRENCIES:
                continue
            grouped.setdefault(base_code, []).append(instrument)

        reports: list[CurrencyPair] = []
        for base_code, candidates in grouped.items():
            candidates.sort(
                key=lambda instrument: (
                    0 if self._is_cached_spot_candidate(instrument.id) else 1,
                    _SPOT_REPORT_QUOTE_PRIORITY.get(instrument.quote_currency.code, 100),
                    instrument.id.value,
                ),
            )
            selected = candidates[0]
            if len(candidates) > 1:
                self._log.debug(
                    f"Resolved SPOT wallet balance mapping for base currency {base_code} "
                    f"to {selected.id.value}",
                )
            reports.append(selected)

        return reports

    def _is_cached_spot_candidate(self, instrument_id: InstrumentId) -> bool:
        return bool(
            self._cache.positions_open(instrument_id=instrument_id)
            or self._cache.orders_open(instrument_id=instrument_id)
        )

    def _build_spot_position_report_from_wallet_balance(
        self,
        instrument: CurrencyPair,
        wallet_balance: Decimal,
    ) -> PositionStatusReport:
        try:
            quantity = instrument.make_qty(str(abs(wallet_balance)), round_down=True)
        except ValueError:
            quantity = Quantity.zero(instrument.size_precision)

        if quantity == 0:
            return PositionStatusReport.create_flat(
                account_id=self.account_id,
                instrument_id=instrument.id,
                size_precision=instrument.size_precision,
                ts_init=self._clock.timestamp_ns(),
                report_id=UUID4(),
            )

        return PositionStatusReport(
            account_id=self.account_id,
            instrument_id=instrument.id,
            position_side=PositionSide.LONG,
            quantity=quantity,
            avg_px_open=None,
            report_id=UUID4(),
            ts_last=self._clock.timestamp_ns(),
            ts_init=self._clock.timestamp_ns(),
        )

    def _check_order_validity(self, order: Order) -> str | None:
        # Check order type valid
        if order.order_type not in self._spot_enum_parser.spot_valid_order_types:
            valid_types = [
                order_type_to_str(t) for t in self._spot_enum_parser.spot_valid_order_types
            ]
            return (
                f"UNSUPPORTED_ORDER_TYPE: {order_type_to_str(order.order_type)} "
                f"not supported for SPOT/MARGIN accounts (valid: {valid_types})"
            )

        # Check time in force valid
        if order.time_in_force not in self._spot_enum_parser.spot_valid_time_in_force:
            valid_tifs = [
                time_in_force_to_str(t) for t in self._spot_enum_parser.spot_valid_time_in_force
            ]
            return (
                f"UNSUPPORTED_TIME_IN_FORCE: {time_in_force_to_str(order.time_in_force)} "
                f"not supported for SPOT/MARGIN accounts (valid: {valid_tifs})"
            )

        # Check post-only
        if order.order_type == OrderType.STOP_LIMIT and order.is_post_only:
            return (
                "UNSUPPORTED_POST_ONLY: STOP_LIMIT post_only orders not supported for SPOT/MARGIN "
                "accounts (order may become a liquidity TAKER)"
            )

        return None

    async def _batch_cancel_orders(self, command: BatchCancelOrders) -> None:
        self._log.warning(
            "Batch cancel orders not supported by Binance Spot/Margin exchange, "
            f"falling back to individual cancellation of {len(command.cancels)} orders",
        )

        # Fallback to individual order cancellation
        successful_cancels = 0
        for cancel_command in command.cancels:
            try:
                await self._cancel_order(cancel_command)
                successful_cancels += 1
            except Exception as e:
                self._log.error(
                    f"Failed to cancel individual order {cancel_command.client_order_id}: {e}",
                )
                self.generate_order_cancel_rejected(
                    cancel_command.strategy_id,
                    cancel_command.instrument_id,
                    cancel_command.client_order_id,
                    cancel_command.venue_order_id,
                    f"Individual cancel fallback failed: {e}",
                    self._clock.timestamp_ns(),
                )

        self._log.info(
            f"Batch cancel fallback completed: {successful_cancels}/{len(command.cancels)} orders cancelled",
        )

    def _handle_user_ws_message(self, raw: bytes) -> None:
        try:
            msg = self._decoder_spot_user_msg.decode(raw)
            self._spot_user_ws_handlers[msg.e](raw)
        except Exception as e:
            self._log.exception(f"Error on handling {raw!r}", e)

    def _handle_account_update(self, raw: bytes) -> None:
        account_msg = self._decoder_spot_account_update.decode(raw)
        account_msg.handle_account_update(self)

    def _handle_execution_report(self, raw: bytes) -> None:
        order_msg = self._decoder_spot_order_update.decode(raw)
        order_msg.handle_execution_report(self)

    def _handle_list_status(self, raw: bytes) -> None:
        self._log.warning("List status (OCO) received")  # Implement

    def _handle_balance_update(self, raw: bytes) -> None:
        self.create_task(self._update_account_state())

    def _handle_listen_key_expired(self, raw: bytes) -> None:
        self._log.warning("Listen key expired")
