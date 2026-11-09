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
"""
Behavioural tests for Phase G0 margin-safety enforcement in the Binance futures
execution client (`futures_default_margin_type`).

Covers the R1 implementation gates:
- C1: a margin-set failure NEVER prevents the order from being submitted.
- C2: the first-touch margin set is bounded (timeout) and proceeds on timeout.
- C3: a per-symbol failure at connect (e.g. -4048) does NOT abort the enforcement loop.
- H2: a -4048 (open position/order) is cached as "unable" and never retried per-submit.
- Reduce-only orders never trigger a margin switch; cancellation propagates.
"""

import asyncio
from unittest.mock import AsyncMock

import pytest

from nautilus_trader.adapters.binance.common.constants import BINANCE_VENUE
from nautilus_trader.adapters.binance.common.enums import BinanceAccountType
from nautilus_trader.adapters.binance.common.enums import BinanceEnvironment
from nautilus_trader.adapters.binance.config import BinanceExecClientConfig
from nautilus_trader.adapters.binance.execution import BinanceCommonExecutionClient
from nautilus_trader.adapters.binance.futures.enums import BinanceFuturesMarginType
from nautilus_trader.adapters.binance.futures.execution import BinanceFuturesExecutionClient
from nautilus_trader.adapters.binance.futures.providers import BinanceFuturesInstrumentProvider
from nautilus_trader.adapters.binance.futures.schemas.account import BinanceFuturesAccountInfo
from nautilus_trader.adapters.binance.futures.schemas.account import BinanceFuturesSymbolConfig
from nautilus_trader.adapters.binance.http.client import BinanceHttpClient
from nautilus_trader.adapters.binance.http.error import BinanceClientError
from nautilus_trader.common.component import LiveClock
from nautilus_trader.common.component import MessageBus
from nautilus_trader.config import InstrumentProviderConfig
from nautilus_trader.core.uuid import UUID4
from nautilus_trader.execution.messages import SubmitOrder
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.identifiers import AccountId
from nautilus_trader.model.objects import Quantity
from nautilus_trader.portfolio.portfolio import Portfolio
from nautilus_trader.test_kit.providers import TestInstrumentProvider
from nautilus_trader.test_kit.stubs.component import TestComponentStubs
from nautilus_trader.test_kit.stubs.identifiers import TestIdStubs
from nautilus_trader.trading.strategy import Strategy


ETHUSDT_PERP_BINANCE = TestInstrumentProvider.ethusdt_perp_binance()

ISOLATED = BinanceFuturesMarginType.ISOLATED
CROSS = BinanceFuturesMarginType.CROSS


def _binance_error(code: int) -> BinanceClientError:
    # get_binance_error_code() parses the JSON code out of the message string.
    return BinanceClientError(
        status=400,
        message=f'{{"code":{code},"msg":"simulated"}}',
        headers={},
    )


def _symbol_config(symbol: str, margin_type: str) -> BinanceFuturesSymbolConfig:
    return BinanceFuturesSymbolConfig(
        symbol=symbol,
        marginType=margin_type,
        isAutoAddMargin=False,
        leverage=10,
        maxNotionalValue="1000000",
    )


class TestBinanceFuturesMarginTypeEnforcement:
    @pytest.fixture(autouse=True)
    def setup(self, request):
        self.loop = request.getfixturevalue("event_loop")

        self.clock = LiveClock()
        self.trader_id = TestIdStubs.trader_id()
        self.venue = BINANCE_VENUE
        self.account_id = AccountId(f"{self.venue.value}-001")

        self.msgbus = MessageBus(trader_id=self.trader_id, clock=self.clock)
        self.cache = TestComponentStubs.cache()

        self.http_client = BinanceHttpClient(
            clock=self.clock,
            api_key="SOME_BINANCE_API_KEY",
            api_secret="SOME_BINANCE_API_SECRET",
            base_url="https://api.binance.com/",
        )
        self.provider = BinanceFuturesInstrumentProvider(
            client=self.http_client,
            clock=self.clock,
            config=InstrumentProviderConfig(load_all=True),
        )
        self.portfolio = Portfolio(msgbus=self.msgbus, cache=self.cache, clock=self.clock)

        dummy_api_secret = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
        self.exec_client = BinanceFuturesExecutionClient(
            loop=self.loop,
            client=self.http_client,
            msgbus=self.msgbus,
            cache=self.cache,
            clock=self.clock,
            instrument_provider=self.provider,
            base_url_ws="",
            config=BinanceExecClientConfig(
                futures_default_margin_type=BinanceFuturesMarginType.ISOLATED,
            ),
            account_type=BinanceAccountType.USDT_FUTURES,
            environment=BinanceEnvironment.LIVE,
            api_key="SOME_BINANCE_API_KEY",
            api_secret=dummy_api_secret,
        )

        self.strategy = Strategy()
        self.strategy.register(
            trader_id=self.trader_id,
            portfolio=self.portfolio,
            msgbus=self.msgbus,
            cache=self.cache,
            clock=self.clock,
        )
        self.cache.add_instrument(ETHUSDT_PERP_BINANCE)

    # -- helpers ---------------------------------------------------------------

    def _make_submit(self, *, reduce_only: bool = False) -> SubmitOrder:
        order = self.strategy.order_factory.market(
            instrument_id=ETHUSDT_PERP_BINANCE.id,
            order_side=OrderSide.SELL if reduce_only else OrderSide.BUY,
            quantity=Quantity.from_int(1),
            reduce_only=reduce_only,
        )
        self.cache.add_order(order, None)
        return SubmitOrder(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            position_id=None,
            order=order,
            command_id=UUID4(),
            ts_init=0,
        )

    def _prepare_signed_config_refresh(self, mocker, symbol_configs, *, mode="enforce"):
        self.exec_client._capital_reservation_mode = mode
        mocker.patch.object(
            self.exec_client._futures_http_account,
            "query_futures_account_info",
            return_value=BinanceFuturesAccountInfo(
                feeTier=0,
                canTrade=True,
                canDeposit=True,
                canWithdraw=True,
                updateTime=0,
                assets=[],
            ),
        )
        mocker.patch.object(self.exec_client, "generate_account_state")
        mocker.patch.object(self.exec_client, "_await_account_registered", return_value=None)
        mock_account = mocker.Mock()
        mock_account.set_leverage = mocker.Mock()
        mocker.patch.object(self.exec_client, "get_account", return_value=mock_account)
        mocker.patch.object(
            self.exec_client,
            "_get_cached_instrument_id",
            return_value=ETHUSDT_PERP_BINANCE.id,
        )
        mocker.patch.object(
            self.exec_client,
            "_get_binance_active_position_symbols",
            return_value=set(),
        )
        if isinstance(symbol_configs, Exception):
            return mocker.patch.object(
                self.exec_client._futures_http_account,
                "query_futures_symbol_config",
                side_effect=symbol_configs,
            )
        return mocker.patch.object(
            self.exec_client._futures_http_account,
            "query_futures_symbol_config",
            return_value=symbol_configs,
        )

    async def _assert_first_touch_uses_cached_margin_type(self, mocker):
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        set_margin_type = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_margin_type

        await self.exec_client._submit_order(self._make_submit())

        set_margin_type.assert_not_awaited()
        base.assert_awaited_once()

    # -- G0-A connect-time enforcement (C3) ------------------------------------

    @pytest.mark.asyncio
    async def test_enforce_sets_isolated_for_flat_cross_symbol(self):
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock
        self.exec_client._get_binance_active_position_symbols = AsyncMock(return_value=set())

        await self.exec_client._enforce_default_margin_type([_symbol_config("BTCUSDT", "CROSSED")])

        set_mock.assert_awaited_once()
        assert set_mock.await_args.args[0] == "BTCUSDT"
        assert set_mock.await_args.args[1] is ISOLATED
        assert self.exec_client._symbol_margin_types["BTCUSDT"] == "ISOLATED"

    @pytest.mark.asyncio
    async def test_enforce_skips_symbol_already_isolated(self):
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock
        self.exec_client._get_binance_active_position_symbols = AsyncMock(return_value=set())

        await self.exec_client._enforce_default_margin_type([_symbol_config("BTCUSDT", "ISOLATED")])

        set_mock.assert_not_awaited()
        assert self.exec_client._symbol_margin_types["BTCUSDT"] == "ISOLATED"

    @pytest.mark.asyncio
    async def test_enforce_skips_symbol_with_open_position(self):
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock
        self.exec_client._get_binance_active_position_symbols = AsyncMock(return_value={"BTCUSDT"})

        await self.exec_client._enforce_default_margin_type([_symbol_config("BTCUSDT", "CROSSED")])

        # Open position → cannot switch (-4048); not attempted, not cached, left for migration.
        set_mock.assert_not_awaited()
        assert "BTCUSDT" not in self.exec_client._symbol_margin_types

    @pytest.mark.asyncio
    async def test_connect_loop_tolerates_4048_and_continues(self):
        # C3: the previous unguarded TaskGroup re-raised an ExceptionGroup on the first
        # -4048, aborting _update_account_state → connect-freeze. The guarded loop must
        # swallow it and keep processing subsequent symbols.
        async def _set(symbol, type_, **kwargs):
            if symbol == "BTCUSDT":
                raise _binance_error(-4048)  # open position/order
            return None

        self.exec_client._futures_http_account.set_margin_type = AsyncMock(side_effect=_set)
        self.exec_client._get_binance_active_position_symbols = AsyncMock(return_value=set())

        # Must not raise.
        await self.exec_client._enforce_default_margin_type(
            [_symbol_config("BTCUSDT", "CROSSED"), _symbol_config("ETHUSDT", "CROSSED")],
        )

        assert self.exec_client._futures_http_account.set_margin_type.await_count == 2
        assert "BTCUSDT" in self.exec_client._margin_type_unable
        assert self.exec_client._symbol_margin_types.get("ETHUSDT") == "ISOLATED"

    @pytest.mark.asyncio
    async def test_connect_loop_tolerates_4047_open_orders(self):
        # F1: -4047 (resting order, e.g. a pre-placed stop) must be handled identically to
        # -4048 — cached "unable", not treated as a generic error.
        self.exec_client._futures_http_account.set_margin_type = AsyncMock(
            side_effect=_binance_error(-4047),
        )
        self.exec_client._get_binance_active_position_symbols = AsyncMock(return_value=set())

        await self.exec_client._enforce_default_margin_type([_symbol_config("BTCUSDT", "CROSSED")])

        assert "BTCUSDT" in self.exec_client._margin_type_unable
        assert "BTCUSDT" not in self.exec_client._symbol_margin_types

    @pytest.mark.asyncio
    async def test_connect_position_query_failure_does_not_abort(self):
        # F2: a raising positionRisk query MUST NOT propagate out of _enforce_default_margin_type
        # (it would abort _update_account_state → connect-freeze, the exact C3 failure class).
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock
        self.exec_client._get_binance_active_position_symbols = AsyncMock(
            side_effect=_binance_error(-1003),  # rate-limit / two-IP storm
        )

        # Must not raise; enforcement is skipped this connect.
        await self.exec_client._enforce_default_margin_type([_symbol_config("BTCUSDT", "CROSSED")])

        set_mock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_connect_explicit_override_survives_default_loop(self):
        # F3: an operator-pinned per-symbol override (BTCUSDT→CROSS) must NOT be flipped to
        # the account-wide default (ISOLATED) by the enforcement loop.
        self.exec_client._margin_types = {"BTCUSDT": CROSS}
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock
        self.exec_client._get_binance_active_position_symbols = AsyncMock(return_value=set())

        # symbolConfig reports BTCUSDT as CROSSED (the explicit pin); default is ISOLATED.
        await self.exec_client._enforce_default_margin_type([_symbol_config("BTCUSDT", "CROSSED")])

        set_mock.assert_not_awaited()  # not flipped to ISOLATED

    @pytest.mark.asyncio
    async def test_submit_explicit_override_not_flipped_by_first_touch(self, mocker):
        # F3 (submit side): the first-touch hook must skip a symbol pinned in the explicit
        # per-symbol override map.
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        self.exec_client._margin_types = {"ETHUSDT": CROSS}
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock

        await self.exec_client._submit_order(self._make_submit())

        set_mock.assert_not_awaited()
        base.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_connect_loop_tolerates_4046_already_set(self):
        self.exec_client._futures_http_account.set_margin_type = AsyncMock(
            side_effect=_binance_error(-4046),
        )
        self.exec_client._get_binance_active_position_symbols = AsyncMock(return_value=set())

        await self.exec_client._enforce_default_margin_type([_symbol_config("BTCUSDT", "CROSSED")])

        # -4046 = already the desired type → cached as done, not "unable".
        assert self.exec_client._symbol_margin_types["BTCUSDT"] == "ISOLATED"
        assert "BTCUSDT" not in self.exec_client._margin_type_unable

    @pytest.mark.asyncio
    async def test_no_enforcement_when_default_none(self):
        self.exec_client._default_margin_type = None
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock
        self.exec_client._get_binance_active_position_symbols = AsyncMock(return_value=set())

        await self.exec_client._enforce_default_margin_type([_symbol_config("BTCUSDT", "CROSSED")])

        set_mock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_connect_generic_error_left_retryable(self):
        # A transient/unknown error at connect must NOT cache the symbol as "unable"
        # (a blip should not permanently disable it for the process — the submit-path
        # first-touch can still fix it).
        self.exec_client._futures_http_account.set_margin_type = AsyncMock(
            side_effect=_binance_error(-1001),  # DISCONNECTED (generic)
        )
        self.exec_client._get_binance_active_position_symbols = AsyncMock(return_value=set())

        await self.exec_client._enforce_default_margin_type([_symbol_config("BTCUSDT", "CROSSED")])

        assert "BTCUSDT" not in self.exec_client._margin_type_unable
        assert "BTCUSDT" not in self.exec_client._symbol_margin_types

    # -- G0-A submit-path first-touch (C1/C2/H2) -------------------------------

    @pytest.mark.asyncio
    async def test_submit_entry_sets_margin_first_touch(self, mocker):
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock

        cmd = self._make_submit()
        await self.exec_client._submit_order(cmd)

        set_mock.assert_awaited_once()
        assert set_mock.await_args.args[0] == "ETHUSDT"
        assert set_mock.await_args.args[1] is ISOLATED
        assert self.exec_client._symbol_margin_types["ETHUSDT"] == "ISOLATED"
        base.assert_awaited_once()  # order always forwarded

    @pytest.mark.asyncio
    async def test_submit_reduce_only_never_sets_margin(self, mocker):
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock

        cmd = self._make_submit(reduce_only=True)
        await self.exec_client._submit_order(cmd)

        set_mock.assert_not_awaited()  # reduce-only → symbol has a position → would -4048
        base.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_submit_fast_path_cache_hit_no_rest_call(self, mocker):
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock
        self.exec_client._symbol_margin_types["ETHUSDT"] = "ISOLATED"  # warmed cache

        cmd = self._make_submit()
        await self.exec_client._submit_order(cmd)

        set_mock.assert_not_awaited()  # zero added cost on the hot path
        base.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_submit_proceeds_when_margin_set_raises(self, mocker):
        # C1: a raised BinanceError must NOT prevent the order from being submitted
        # (else generate_order_submitted/rejected never fire → order silently lost).
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        self.exec_client._futures_http_account.set_margin_type = AsyncMock(
            side_effect=_binance_error(-1001),
        )

        cmd = self._make_submit()
        await self.exec_client._submit_order(cmd)  # must not raise

        base.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_submit_proceeds_on_timeout(self, mocker):
        # C2: the first-touch set is bounded; a timeout proceeds with the submit.
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        self.exec_client._futures_http_account.set_margin_type = AsyncMock(
            side_effect=TimeoutError(),  # simulates asyncio.wait_for expiry
        )

        cmd = self._make_submit()
        await self.exec_client._submit_order(cmd)

        base.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_submit_4048_caches_unable_and_does_not_retry(self, mocker):
        # H2: -4048 (open position/resting order) is cached "unable"; the hot path
        # must not re-attempt the set on subsequent submits.
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        set_mock = AsyncMock(side_effect=_binance_error(-4048))
        self.exec_client._futures_http_account.set_margin_type = set_mock

        await self.exec_client._submit_order(self._make_submit())
        await self.exec_client._submit_order(self._make_submit())

        assert "ETHUSDT" in self.exec_client._margin_type_unable
        set_mock.assert_awaited_once()  # attempted once, never retried
        assert base.await_count == 2  # both orders forwarded

    @pytest.mark.asyncio
    async def test_submit_generic_error_caches_unable(self, mocker):
        # On the submit path (unlike connect), a generic error caches "unable" to avoid
        # a per-submit REST retry (R1 H2).
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        set_mock = AsyncMock(side_effect=_binance_error(-1001))
        self.exec_client._futures_http_account.set_margin_type = set_mock

        await self.exec_client._submit_order(self._make_submit())
        await self.exec_client._submit_order(self._make_submit())

        assert "ETHUSDT" in self.exec_client._margin_type_unable
        set_mock.assert_awaited_once()
        assert base.await_count == 2

    @pytest.mark.asyncio
    async def test_submit_cancelled_error_propagates_and_order_not_forwarded(self, mocker):
        # Cancellation is NOT swallowed: a cancelled submit task must abort (not submit),
        # unlike every other error which proceeds.
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        self.exec_client._futures_http_account.set_margin_type = AsyncMock(
            side_effect=asyncio.CancelledError(),
        )

        with pytest.raises(asyncio.CancelledError):
            await self.exec_client._submit_order(self._make_submit())

        base.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_submit_no_enforcement_when_default_none(self, mocker):
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        self.exec_client._default_margin_type = None
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock

        await self.exec_client._submit_order(self._make_submit())

        set_mock.assert_not_awaited()  # flag OFF → zero behaviour change
        base.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_observe_preserves_legacy_first_touch_margin_mutation(self, mocker):
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        self.exec_client._capital_reservation_mode = "observe"
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock

        await self.exec_client._submit_order(self._make_submit())

        set_mock.assert_awaited_once()
        base.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_enforce_first_touch_mismatch_is_read_only_and_forwards_to_final_fence(
        self,
        mocker,
    ):
        base = mocker.patch.object(
            BinanceCommonExecutionClient,
            "_submit_order",
            new_callable=AsyncMock,
        )
        self.exec_client._capital_reservation_mode = "enforce"
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock

        await self.exec_client._submit_order(self._make_submit())

        set_mock.assert_not_awaited()
        base.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_enforce_connect_refresh_caches_signed_config_without_configuration_posts(
        self,
        mocker,
    ):
        self.exec_client._capital_reservation_mode = "enforce"
        self.exec_client._leverages = {"ETHUSDT": 4}
        self.exec_client._margin_types = {"ETHUSDT": ISOLATED}
        self.exec_client._default_margin_type = ISOLATED
        self.exec_client._symbol_leverages = {"BTCUSDT": 25}
        self.exec_client._symbol_margin_types = {"BTCUSDT": "ISOLATED"}
        self.exec_client._symbol_config_cached_at_ns = 1
        set_leverage = AsyncMock()
        set_margin_type = AsyncMock()
        self.exec_client._futures_http_account.set_leverage = set_leverage
        self.exec_client._futures_http_account.set_margin_type = set_margin_type
        mocker.patch.object(
            self.exec_client._futures_http_account,
            "query_futures_account_info",
            return_value=mocker.Mock(
                canTrade=True,
                updateTime=0,
                totalWalletBalance="0",
                totalMarginBalance="0",
                totalInitialMargin="0",
                totalMaintMargin="0",
                totalUnrealizedProfit="0",
                totalCrossWalletBalance="0",
                totalCrossUnPnl="0",
                availableBalance="0",
                maxWithdrawAmount="0",
                parse_to_account_balances=mocker.Mock(return_value=[]),
                parse_to_margin_balances=mocker.Mock(return_value=[]),
            ),
        )
        mocker.patch.object(self.exec_client, "generate_account_state")
        mocker.patch.object(self.exec_client, "_await_account_registered", return_value=None)
        mock_account = mocker.Mock()
        mock_account.set_leverage = mocker.Mock()
        mocker.patch.object(self.exec_client, "get_account", return_value=mock_account)
        mocker.patch.object(
            self.exec_client._futures_http_account,
            "query_futures_symbol_config",
            return_value=[_symbol_config("ETHUSDT", "CROSSED")],
        )
        mocker.patch.object(
            self.exec_client,
            "_get_cached_instrument_id",
            return_value=ETHUSDT_PERP_BINANCE.id,
        )

        await self.exec_client._update_account_state()

        set_leverage.assert_not_awaited()
        set_margin_type.assert_not_awaited()
        assert self.exec_client._symbol_leverages == {"ETHUSDT": 10}
        assert self.exec_client._symbol_margin_types == {"ETHUSDT": "CROSSED"}
        assert self.exec_client._symbol_config_cached_at_ns not in (None, 1)

    @pytest.mark.asyncio
    async def test_signed_config_refresh_empty_result_removes_all_cached_symbols(self, mocker):
        self.exec_client._symbol_leverages = {"ETHUSDT": 4, "BTCUSDT": 25}
        self.exec_client._symbol_margin_types = {
            "ETHUSDT": "ISOLATED",
            "BTCUSDT": "CROSSED",
        }
        self.exec_client._symbol_config_cached_at_ns = 1
        self._prepare_signed_config_refresh(mocker, [])

        await self.exec_client._update_account_state()

        assert self.exec_client._symbol_leverages == {}
        assert self.exec_client._symbol_margin_types == {}
        assert self.exec_client._symbol_config_cached_at_ns not in (None, 1)

    def test_account_config_update_invalidates_signed_config_cache(self):
        self.exec_client._capital_reservation_mode = "enforce"
        self.exec_client._symbol_leverages = {"ETHUSDT": 4}
        self.exec_client._symbol_margin_types = {"ETHUSDT": "ISOLATED"}
        self.exec_client._symbol_config_cached_at_ns = self.clock.timestamp_ns()

        self.exec_client._handle_account_config_update(b'{"e":"ACCOUNT_CONFIG_UPDATE"}')

        assert self.exec_client._symbol_leverages == {}
        assert self.exec_client._symbol_margin_types == {}
        assert self.exec_client._symbol_config_cached_at_ns is None

    @pytest.mark.asyncio
    async def test_failed_signed_config_refresh_cannot_retain_fresh_match(self, mocker):
        self.exec_client._symbol_leverages = {"ETHUSDT": 4}
        self.exec_client._symbol_margin_types = {"ETHUSDT": "ISOLATED"}
        self.exec_client._symbol_config_cached_at_ns = self.clock.timestamp_ns()
        self._prepare_signed_config_refresh(mocker, RuntimeError("signed config unavailable"))

        with pytest.raises(RuntimeError, match="signed config unavailable"):
            await self.exec_client._update_account_state()

        assert self.exec_client._symbol_leverages == {}
        assert self.exec_client._symbol_margin_types == {}
        assert self.exec_client._symbol_config_cached_at_ns is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("mode", ["off", "observe"])
    async def test_legacy_mode_leverage_config_event_preserves_margin_first_touch_cache(
        self,
        mocker,
        mode,
    ):
        self.exec_client._capital_reservation_mode = mode
        self.exec_client._symbol_leverages = {"ETHUSDT": 4}
        self.exec_client._symbol_margin_types = {"ETHUSDT": "ISOLATED"}
        cached_at_ns = self.clock.timestamp_ns()
        self.exec_client._symbol_config_cached_at_ns = cached_at_ns

        self.exec_client._handle_account_config_update(
            b'{"e":"ACCOUNT_CONFIG_UPDATE","ac":{"s":"ETHUSDT","l":5}}',
        )

        await self._assert_first_touch_uses_cached_margin_type(mocker)
        assert self.exec_client._symbol_margin_types == {"ETHUSDT": "ISOLATED"}
        assert self.exec_client._symbol_config_cached_at_ns == cached_at_ns

    @pytest.mark.asyncio
    @pytest.mark.parametrize("mode", ["off", "observe"])
    async def test_legacy_mode_failed_signed_refresh_preserves_margin_first_touch_cache(
        self,
        mocker,
        mode,
    ):
        self.exec_client._symbol_margin_types = {"ETHUSDT": "ISOLATED"}
        cached_at_ns = self.clock.timestamp_ns()
        self.exec_client._symbol_config_cached_at_ns = cached_at_ns
        self._prepare_signed_config_refresh(
            mocker,
            RuntimeError("signed config unavailable"),
            mode=mode,
        )

        with pytest.raises(RuntimeError, match="signed config unavailable"):
            await self.exec_client._update_account_state()

        await self._assert_first_touch_uses_cached_margin_type(mocker)
        assert self.exec_client._symbol_margin_types == {"ETHUSDT": "ISOLATED"}
        assert self.exec_client._symbol_config_cached_at_ns == cached_at_ns

    @pytest.mark.asyncio
    @pytest.mark.parametrize("mode", ["off", "observe"])
    async def test_legacy_mode_partial_signed_refresh_merges_margin_first_touch_cache(
        self,
        mocker,
        mode,
    ):
        self.exec_client._symbol_margin_types = {"ETHUSDT": "ISOLATED"}
        self.exec_client._symbol_config_cached_at_ns = self.clock.timestamp_ns()
        self._prepare_signed_config_refresh(
            mocker,
            [_symbol_config("BTCUSDT", "ISOLATED")],
            mode=mode,
        )

        await self.exec_client._update_account_state()

        await self._assert_first_touch_uses_cached_margin_type(mocker)
        assert self.exec_client._symbol_margin_types == {
            "ETHUSDT": "ISOLATED",
            "BTCUSDT": "ISOLATED",
        }

    @pytest.mark.asyncio
    async def test_enforce_direct_configuration_mutation_helper_is_fail_closed(self):
        self.exec_client._capital_reservation_mode = "enforce"
        set_mock = AsyncMock()
        self.exec_client._futures_http_account.set_margin_type = set_mock

        await self.exec_client._try_switch_margin_type("ETHUSDT", ISOLATED)

        set_mock.assert_not_awaited()
