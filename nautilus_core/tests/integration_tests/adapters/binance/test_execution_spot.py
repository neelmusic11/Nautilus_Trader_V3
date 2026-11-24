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
import os
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from nautilus_trader.adapters.binance.common.constants import BINANCE_VENUE
from nautilus_trader.adapters.binance.common.enums import BinanceAccountType
from nautilus_trader.adapters.binance.common.enums import BinanceEnvironment
from nautilus_trader.adapters.binance.config import BinanceExecClientConfig
from nautilus_trader.adapters.binance.http.client import BinanceHttpClient
from nautilus_trader.adapters.binance.spot.execution import BinanceSpotExecutionClient
from nautilus_trader.adapters.binance.spot.providers import BinanceSpotInstrumentProvider
from nautilus_trader.adapters.binance.spot.schemas.account import BinanceSpotAccountInfo
from nautilus_trader.adapters.binance.spot.schemas.account import BinanceSpotBalanceInfo
from nautilus_trader.common.component import LiveClock
from nautilus_trader.common.component import MessageBus
from nautilus_trader.config import InstrumentProviderConfig
from nautilus_trader.config import StrategyConfig
from nautilus_trader.core.nautilus_pyo3 import HttpMethod
from nautilus_trader.core.uuid import UUID4
from nautilus_trader.data.engine import DataEngine
from nautilus_trader.execution.engine import ExecutionEngine
from nautilus_trader.execution.messages import CancelAllOrders
from nautilus_trader.execution.messages import GeneratePositionStatusReports
from nautilus_trader.execution.messages import SubmitOrder
from nautilus_trader.execution.messages import SubmitOrderList
from nautilus_trader.model.currencies import USDC
from nautilus_trader.model.currencies import USDT
from nautilus_trader.model.enums import OmsType
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.enums import PositionSide
from nautilus_trader.model.identifiers import AccountId
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.identifiers import OrderListId
from nautilus_trader.model.identifiers import PositionId
from nautilus_trader.model.identifiers import Symbol
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Money
from nautilus_trader.model.objects import Price
from nautilus_trader.model.objects import Quantity
from nautilus_trader.model.orders import OrderList
from nautilus_trader.model.position import Position
from nautilus_trader.portfolio.portfolio import Portfolio
from nautilus_trader.risk.engine import RiskEngine
from nautilus_trader.test_kit.functions import eventually
from nautilus_trader.test_kit.providers import TestInstrumentProvider
from nautilus_trader.test_kit.stubs.component import TestComponentStubs
from nautilus_trader.test_kit.stubs.events import TestEventStubs
from nautilus_trader.test_kit.stubs.identifiers import TestIdStubs
from nautilus_trader.trading.strategy import Strategy
from nui.sdk.client import NautilusUIClient


ETHUSDT_BINANCE = TestInstrumentProvider.ethusdt_binance()
ADAUSDT_BINANCE = TestInstrumentProvider.adausdt_binance()
ADABTC_BINANCE = TestInstrumentProvider.adabtc_binance()


class TestBinanceSpotExecutionClient:
    @pytest.fixture(autouse=True)
    def setup(self, request):
        # Fixture Setup
        self.loop = request.getfixturevalue("event_loop")
        self.loop.set_debug(True)

        self.clock = LiveClock()

        self.trader_id = TestIdStubs.trader_id()
        self.venue = BINANCE_VENUE
        self.account_id = AccountId(f"{self.venue.value}-001")

        self.msgbus = MessageBus(
            trader_id=self.trader_id,
            clock=self.clock,
        )

        self.cache = TestComponentStubs.cache()

        self.http_client = BinanceHttpClient(
            clock=self.clock,
            api_key="SOME_BINANCE_API_KEY",
            api_secret="SOME_BINANCE_API_SECRET",
            base_url="https://api.binance.com/",  # Spot/Margin
        )

        self.provider = BinanceSpotInstrumentProvider(
            client=self.http_client,
            clock=self.clock,
            config=InstrumentProviderConfig(load_all=True),
        )

        self.portfolio = Portfolio(
            msgbus=self.msgbus,
            cache=self.cache,
            clock=self.clock,
        )

        self.data_engine = DataEngine(
            msgbus=self.msgbus,
            cache=self.cache,
            clock=self.clock,
        )

        self.exec_engine = ExecutionEngine(
            msgbus=self.msgbus,
            cache=self.cache,
            clock=self.clock,
        )

        self.risk_engine = RiskEngine(
            portfolio=self.portfolio,
            msgbus=self.msgbus,
            cache=self.cache,
            clock=self.clock,
        )

        # Base64-encoded 32 zero bytes for Ed25519 private key (test only)
        dummy_api_secret = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="

        self.exec_client = BinanceSpotExecutionClient(
            loop=self.loop,
            client=self.http_client,
            msgbus=self.msgbus,
            cache=self.cache,
            clock=self.clock,
            instrument_provider=self.provider,
            base_url_ws="",  # Not required for testing
            config=BinanceExecClientConfig(),
            account_type=BinanceAccountType.SPOT,
            environment=BinanceEnvironment.LIVE,
            api_key="SOME_BINANCE_API_KEY",
            api_secret=dummy_api_secret,
        )

        self.exec_engine.register_client(self.exec_client)

        self.strategy = Strategy()
        self.strategy.register(
            trader_id=self.trader_id,
            portfolio=self.portfolio,
            msgbus=self.msgbus,
            cache=self.cache,
            clock=self.clock,
        )

        return

    def _spot_entry_accounting(self, **overrides):
        accounting = {
            "classification": "ENTRY_INCREASE",
            "request_id": "request-spot-001",
            "reservation_id": "00000000-0000-0000-0000-000000000201",
            "approved_order_quantity": "1.000000000000000000",
            "approved_reservation_requirement": "100.000000000000000000",
            "owner_strategy_id": str(self.strategy.id),
            "symbol": "ETHUSDT",
            "position_side": "BOTH",
            "native_side": "BUY",
            "claim_id": "00000000-0000-0000-0000-000000000202",
        }
        accounting.update(overrides)
        return accounting

    def _spot_market_order(self, side=OrderSide.BUY, quantity="1", *, reduce_only=False):
        return self.strategy.order_factory.market(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=side,
            quantity=Quantity.from_str(quantity),
            reduce_only=reduce_only,
        )

    def test_enforce_accepts_exact_spot_entry_envelope(self):
        self.exec_client._capital_reservation_mode = "enforce"
        order = self._spot_market_order()

        error = self.exec_client._validate_capital_reservation_order(
            order,
            None,
            {"accounting": self._spot_entry_accounting()},
        )

        assert error is None

    def test_enforce_accepts_actual_strategies_spot_envelope(self):
        strategies_repo = os.environ.get("NTV3_STRATEGIES_REPO")
        if not strategies_repo or not Path(strategies_repo).is_dir():
            pytest.skip("set NTV3_STRATEGIES_REPO for the cross-repository contract lane")
        sys.path.insert(0, strategies_repo)
        try:
            from strategies.shared.strategy_capital import _fixed_capital_adapter_envelope

            accounting = _fixed_capital_adapter_envelope(
                futures=False,
                request_id="request-spot-001",
                reservation_id="00000000-0000-0000-0000-000000000201",
                submitted_quantity=Decimal("1.000000000000000000"),
                reservation_requirement=Decimal("100.000000000000000000"),
                owner_strategy_id=str(self.strategy.id),
                owner_instance_id=None,
                instrument_id="ETHUSDT.BINANCE",
                position_side="BOTH",
                native_side="BUY",
                claim_id="00000000-0000-0000-0000-000000000202",
                lease_id=None,
                lease_generation=None,
                desired_leverage=None,
                desired_margin_type=None,
                signed_readback_at=None,
            )
        finally:
            sys.path.remove(strategies_repo)

        self.exec_client._capital_reservation_mode = "enforce"
        error = self.exec_client._validate_capital_reservation_order(
            self._spot_market_order(),
            None,
            {"accounting": accounting},
        )

        assert error is None

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("owner_instance_id", "spot-runner-001"),
            ("lease_id", "00000000-0000-0000-0000-000000000203"),
            ("lease_generation", 2),
            ("desired_leverage", 1),
            ("desired_margin_type", "CROSSED"),
            ("recovery_required", False),
            ("signed_config_readback", {}),
        ],
    )
    def test_enforce_rejects_futures_only_spot_entry_evidence(self, field, value):
        self.exec_client._capital_reservation_mode = "enforce"
        accounting = self._spot_entry_accounting()
        accounting[field] = value

        error = self.exec_client._validate_capital_reservation_order(
            self._spot_market_order(),
            None,
            {"accounting": accounting},
        )

        assert error is not None

    @pytest.mark.parametrize(
        "overrides",
        [
            {"owner_strategy_id": "S-OTHER"},
            {"symbol": "BTCUSDT"},
            {"position_side": "LONG"},
            {"native_side": "SELL"},
            {"approved_order_quantity": "2.000000000000000000"},
        ],
    )
    def test_enforce_rejects_contradictory_spot_entry_envelope(self, overrides):
        self.exec_client._capital_reservation_mode = "enforce"

        error = self.exec_client._validate_capital_reservation_order(
            self._spot_market_order(),
            None,
            {"accounting": self._spot_entry_accounting(**overrides)},
        )

        assert error is not None

    @pytest.mark.parametrize(
        ("side", "native_side", "expected"),
        [
            (OrderSide.BUY, "BUY", None),
            (OrderSide.BUY, "SELL", "NATIVE_SIDE"),
            (OrderSide.SELL, "SELL", None),
            (OrderSide.SELL, "BUY", "NATIVE_SIDE"),
        ],
    )
    def test_review_spot_both_requires_exact_native_side(self, side, native_side, expected):
        self.exec_client._capital_reservation_mode = "enforce"

        error = self.exec_client._validate_capital_reservation_order(
            self._spot_market_order(side=side),
            None,
            {"accounting": self._spot_entry_accounting(native_side=native_side)},
        )

        if expected is None:
            assert error is None
        else:
            assert expected in error

    @pytest.mark.parametrize(
        ("overrides", "expected"),
        [
            ({"native_side": "buy"}, "NATIVE_SIDE"),
            ({"reservation_id": "reservation-spot-001"}, "RESERVATION_ID"),
            ({"claim_id": "claim-spot-001"}, "CLAIM_ID"),
            ({"request_id": "r" * 129}, "REQUEST_ID"),
            ({"approved_order_quantity": "1" * 21}, "ORDER_QUANTITY"),
            ({"approved_order_quantity": "1.0000000000000000001"}, "ORDER_QUANTITY"),
            (
                {"approved_reservation_requirement": "1.0000000000000000001"},
                "RESERVATION_REQUIREMENT",
            ),
        ],
    )
    def test_review_enforce_rejects_unbounded_or_noncanonical_spot_evidence(
        self,
        overrides,
        expected,
    ):
        self.exec_client._capital_reservation_mode = "enforce"

        error = self.exec_client._validate_capital_reservation_order(
            self._spot_market_order(),
            None,
            {"accounting": self._spot_entry_accounting(**overrides)},
        )

        assert expected in error

    def test_enforce_spot_exit_requires_classification_and_cached_native_quantity(self):
        self.exec_client._capital_reservation_mode = "enforce"
        entry = self._spot_market_order(quantity="2")
        fill = TestEventStubs.order_filled(
            entry,
            instrument=ETHUSDT_BINANCE,
            strategy_id=self.strategy.id,
            position_id=PositionId(f"{ETHUSDT_BINANCE.id}-BOTH"),
        )
        self.cache.add_position(Position(ETHUSDT_BINANCE, fill), OmsType.NETTING)
        exit_order = self._spot_market_order(side=OrderSide.SELL, quantity="1")

        proven = self.exec_client._validate_capital_reservation_order(
            exit_order,
            None,
            {"accounting": {"classification": "EXIT_REDUCE"}},
        )
        spoofed_side = self.exec_client._validate_capital_reservation_order(
            self._spot_market_order(side=OrderSide.BUY, quantity="1"),
            None,
            {"accounting": {"classification": "EXIT_REDUCE"}},
        )
        oversized = self.exec_client._validate_capital_reservation_order(
            self._spot_market_order(side=OrderSide.SELL, quantity="3"),
            None,
            {"accounting": {"classification": "EXIT_REDUCE"}},
        )

        assert proven is None
        assert spoofed_side is not None
        assert oversized is not None

    def test_enforce_accepts_actual_s11_force_exit_order_and_classification(self):
        self.cache.add_instrument(ETHUSDT_BINANCE)
        entry = self._spot_market_order(quantity="2")
        fill = TestEventStubs.order_filled(
            entry,
            instrument=ETHUSDT_BINANCE,
            strategy_id=self.strategy.id,
            position_id=PositionId(f"{ETHUSDT_BINANCE.id}-BOTH"),
        )
        self.cache.add_position(Position(ETHUSDT_BINANCE, fill), OmsType.NETTING)
        submitted = []
        actor = SimpleNamespace(
            cache=self.cache,
            id=self.strategy.id,
            order_factory=self.strategy.order_factory,
            submit_order=lambda order, **kwargs: submitted.append((order, kwargs)),
        )
        client = NautilusUIClient.__new__(NautilusUIClient)
        client._actor = actor
        client.log = lambda *_args, **_kwargs: None

        client._submit_close_via_pg(
            {
                "nt_position_id": f"{ETHUSDT_BINANCE.id}-BOTH",
                "instrument_id": str(ETHUSDT_BINANCE.id),
                "symbol": "ETHUSDT",
                "qty": 1.0,
                "pos_dir": 1,
                "entry_price": 100.0,
            },
            fraction=1.0,
            reduce_only=True,
            order_type="market",
            command_id=4,
        )

        order, submit_kwargs = submitted[0]
        assert submit_kwargs["params"] == {
            "accounting": {"classification": "EXIT_REDUCE"},
        }
        self.exec_client._capital_reservation_mode = "enforce"
        assert self.exec_client._validate_capital_reservation_order(
            order,
            None,
            submit_kwargs["params"],
        ) is None

    @pytest.mark.parametrize("side", [OrderSide.BUY, OrderSide.SELL])
    def test_enforce_spot_reduce_only_without_native_inventory_is_denied(self, side):
        self.exec_client._capital_reservation_mode = "enforce"

        error = self.exec_client._validate_capital_reservation_order(
            self._spot_market_order(side=side, reduce_only=True),
            None,
            None,
        )

        assert error is not None

    def test_enforce_spot_reduce_only_accepts_canonical_native_inventory_proof(self):
        self.exec_client._capital_reservation_mode = "enforce"
        entry = self._spot_market_order(quantity="2")
        fill = TestEventStubs.order_filled(
            entry,
            instrument=ETHUSDT_BINANCE,
            strategy_id=self.strategy.id,
            position_id=PositionId(f"{ETHUSDT_BINANCE.id}-BOTH"),
        )
        self.cache.add_position(Position(ETHUSDT_BINANCE, fill), OmsType.NETTING)

        error = self.exec_client._validate_capital_reservation_order(
            self._spot_market_order(
                side=OrderSide.SELL,
                quantity="1",
                reduce_only=True,
            ),
            None,
            {"accounting": {"classification": "EXIT_REDUCE"}},
        )

        assert error is None

    def _add_submitted_spot_exit(self, quantity):
        order = self._spot_market_order(side=OrderSide.SELL, quantity=quantity)
        self.cache.add_order(order, None)
        order.apply(TestEventStubs.order_submitted(order))
        self.cache.update_order(order)
        return order

    @pytest.mark.parametrize(
        ("new_quantity", "expected"),
        [("0.5", "UNCLASSIFIED"), ("0.4", None)],
    )
    def test_review_exit_subtracts_deduplicated_submitted_spot_leaves(
        self,
        new_quantity,
        expected,
    ):
        self.exec_client._capital_reservation_mode = "enforce"
        entry = self._spot_market_order(quantity="1")
        fill = TestEventStubs.order_filled(
            entry,
            instrument=ETHUSDT_BINANCE,
            strategy_id=self.strategy.id,
            position_id=PositionId(f"{ETHUSDT_BINANCE.id}-BOTH"),
        )
        self.cache.add_position(Position(ETHUSDT_BINANCE, fill), OmsType.NETTING)
        self._add_submitted_spot_exit("0.6")

        error = self.exec_client._validate_capital_reservation_order(
            self._spot_market_order(side=OrderSide.SELL, quantity=new_quantity),
            None,
            {"accounting": {"classification": "EXIT_REDUCE"}},
        )

        if expected is None:
            assert error is None
        else:
            assert expected in error

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("quantity", "expected_routes"), [("0.75", 0), ("0.5", 2)])
    async def test_enforce_spot_exit_list_is_bounded_by_grouped_native_quantity(
        self,
        mocker,
        quantity,
        expected_routes,
    ):
        self.exec_client._capital_reservation_mode = "enforce"
        entry = self._spot_market_order(quantity="1")
        fill = TestEventStubs.order_filled(
            entry,
            instrument=ETHUSDT_BINANCE,
            strategy_id=self.strategy.id,
            position_id=PositionId(f"{ETHUSDT_BINANCE.id}-BOTH"),
        )
        self.cache.add_position(Position(ETHUSDT_BINANCE, fill), OmsType.NETTING)
        orders = [
            self._spot_market_order(side=OrderSide.SELL, quantity=quantity) for _ in range(2)
        ]
        order_list = OrderList(OrderListId(f"OL-TASK43-SPOT-{quantity}"), orders)
        for order in orders:
            self.cache.add_order(order, None)
        final_order_method = AsyncMock()
        self.exec_client._submit_order_method[orders[0].order_type] = final_order_method
        denied = mocker.patch.object(self.exec_client, "generate_order_denied")
        command = SubmitOrderList(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            order_list=order_list,
            position_id=None,
            command_id=UUID4(),
            ts_init=0,
            params={"accounting": {"classification": "EXIT_REDUCE"}},
        )

        await self.exec_client._submit_order_list(command)

        assert final_order_method.await_count == expected_routes
        assert denied.call_count == (0 if expected_routes else 2)

    @pytest.mark.asyncio
    async def test_review_blocked_spot_exit_does_not_stall_independent_list_group(self):
        self.exec_client._capital_reservation_mode = "enforce"
        for instrument in (ETHUSDT_BINANCE, ADAUSDT_BINANCE):
            entry = self.strategy.order_factory.market(
                instrument_id=instrument.id,
                order_side=OrderSide.BUY,
                quantity=Quantity.from_str("1"),
            )
            fill = TestEventStubs.order_filled(
                entry,
                instrument=instrument,
                strategy_id=self.strategy.id,
                position_id=PositionId(f"{instrument.id}-BOTH"),
            )
            self.cache.add_position(Position(instrument, fill), OmsType.NETTING)

        blocked = self._spot_market_order(side=OrderSide.SELL, quantity="0.4")
        independent_orders = [
            self.strategy.order_factory.market(
                instrument_id=ADAUSDT_BINANCE.id,
                order_side=OrderSide.SELL,
                quantity=Quantity.from_str("0.25"),
            )
            for _ in range(2)
        ]
        self.cache.add_order(blocked, None)
        for order in independent_orders:
            self.cache.add_order(order, None)
        blocked_post_started = asyncio.Event()
        independent_list_completed = asyncio.Event()
        release_blocked_post = asyncio.Event()
        independent_routes = 0

        async def route(order, *_args):
            nonlocal independent_routes
            if order is blocked:
                blocked_post_started.set()
                await release_blocked_post.wait()
            else:
                independent_routes += 1
                if independent_routes == len(independent_orders):
                    independent_list_completed.set()

        self.exec_client._submit_order_method[blocked.order_type] = AsyncMock(side_effect=route)
        blocked_command = SubmitOrder(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            position_id=None,
            order=blocked,
            command_id=UUID4(),
            ts_init=0,
            params={"accounting": {"classification": "EXIT_REDUCE"}},
        )
        independent_command = SubmitOrderList(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            order_list=OrderList(
                OrderListId("OL-TASK43-SPOT-INDEPENDENT"),
                independent_orders,
            ),
            position_id=None,
            command_id=UUID4(),
            ts_init=0,
            params={"accounting": {"classification": "EXIT_REDUCE"}},
        )

        blocked_task = asyncio.create_task(self.exec_client._submit_order(blocked_command))
        await asyncio.wait_for(blocked_post_started.wait(), timeout=1)
        independent_task = asyncio.create_task(
            self.exec_client._submit_order_list(independent_command),
        )
        try:
            await asyncio.wait_for(independent_list_completed.wait(), timeout=0.5)
            independent_completed_before_release = True
        except TimeoutError:
            independent_completed_before_release = False
        release_blocked_post.set()
        await asyncio.gather(blocked_task, independent_task)

        assert independent_completed_before_release
        assert independent_routes == 2

    @staticmethod
    def _spot_account_info(*balances: tuple[str, str, str]) -> BinanceSpotAccountInfo:
        return BinanceSpotAccountInfo(
            makerCommission=0,
            takerCommission=0,
            buyerCommission=0,
            sellerCommission=0,
            canTrade=True,
            canWithdraw=True,
            canDeposit=True,
            updateTime=0,
            accountType=BinanceAccountType.SPOT,
            balances=[
                BinanceSpotBalanceInfo(asset=asset, free=free, locked=locked)
                for asset, free, locked in balances
            ],
            permissions=["SPOT"],
        )

    @pytest.mark.asyncio
    async def test_generate_position_status_reports_for_spot_cash_instrument_from_wallet_balance(
        self,
    ):
        # Arrange
        self.cache.add_instrument(ETHUSDT_BINANCE)
        self.provider.get_all = lambda: {ETHUSDT_BINANCE.id: ETHUSDT_BINANCE}
        self.exec_client._spot_http_account.query_spot_account_info = AsyncMock(
            return_value=self._spot_account_info(("ETH", "1.25", "0.05")),
        )

        # Act
        reports = await self.exec_client.generate_position_status_reports(
            command=GeneratePositionStatusReports(
                instrument_id=ETHUSDT_BINANCE.id,
                start=None,
                end=None,
                command_id=TestIdStubs.uuid(),
                ts_init=0,
            ),
        )

        # Assert
        assert len(reports) == 1
        report = reports[0]
        assert report.instrument_id == ETHUSDT_BINANCE.id
        assert report.position_side == PositionSide.LONG
        assert report.quantity == ETHUSDT_BINANCE.make_qty("1.30", round_down=True)

    @pytest.mark.asyncio
    async def test_generate_position_status_reports_for_spot_cash_instrument_flat_when_wallet_balance_zero(
        self,
    ):
        self.cache.add_instrument(ETHUSDT_BINANCE)
        self.provider.get_all = lambda: {ETHUSDT_BINANCE.id: ETHUSDT_BINANCE}
        self.exec_client._spot_http_account.query_spot_account_info = AsyncMock(
            return_value=self._spot_account_info(("USDT", "100", "0")),
        )

        reports = await self.exec_client.generate_position_status_reports(
            command=GeneratePositionStatusReports(
                instrument_id=ETHUSDT_BINANCE.id,
                start=None,
                end=None,
                command_id=TestIdStubs.uuid(),
                ts_init=0,
            ),
        )

        assert len(reports) == 1
        report = reports[0]
        assert report.instrument_id == ETHUSDT_BINANCE.id
        assert report.position_side == PositionSide.FLAT
        assert report.quantity == ETHUSDT_BINANCE.make_qty("0", round_down=True)

    @pytest.mark.asyncio
    async def test_generate_position_status_reports_for_spot_cash_all_positions_from_wallet_balances(
        self,
    ):
        # Arrange
        self.cache.add_instrument(ETHUSDT_BINANCE)
        self.cache.add_instrument(ADAUSDT_BINANCE)
        self.provider.get_all = lambda: {
            ETHUSDT_BINANCE.id: ETHUSDT_BINANCE,
            ADAUSDT_BINANCE.id: ADAUSDT_BINANCE,
        }
        self.exec_client._spot_http_account.query_spot_account_info = AsyncMock(
            return_value=self._spot_account_info(
                ("ETH", "0.50", "0"),
                ("ADA", "10", "2.5"),
                ("USDT", "1000", "0"),
            ),
        )

        # Act
        reports = await self.exec_client.generate_position_status_reports(
            command=GeneratePositionStatusReports(
                instrument_id=None,
                start=None,
                end=None,
                command_id=TestIdStubs.uuid(),
                ts_init=0,
            ),
        )

        # Assert
        assert len(reports) == 2
        by_instrument = {report.instrument_id: report for report in reports}
        assert by_instrument[ETHUSDT_BINANCE.id].position_side == PositionSide.LONG
        assert by_instrument[ETHUSDT_BINANCE.id].quantity == ETHUSDT_BINANCE.make_qty(
            "0.50",
            round_down=True,
        )
        assert by_instrument[ADAUSDT_BINANCE.id].position_side == PositionSide.LONG
        assert by_instrument[ADAUSDT_BINANCE.id].quantity == ADAUSDT_BINANCE.make_qty(
            "12.5",
            round_down=True,
        )

    @pytest.mark.asyncio
    async def test_generate_position_status_reports_prefers_usdt_pair_for_ambiguous_spot_wallet_balance(
        self,
    ):
        self.cache.add_instrument(ADAUSDT_BINANCE)
        self.cache.add_instrument(ADABTC_BINANCE)
        self.provider.get_all = lambda: {
            ADAUSDT_BINANCE.id: ADAUSDT_BINANCE,
            ADABTC_BINANCE.id: ADABTC_BINANCE,
        }
        self.exec_client._spot_http_account.query_spot_account_info = AsyncMock(
            return_value=self._spot_account_info(
                ("ADA", "10", "2.5"),
                ("USDT", "1000", "0"),
            ),
        )

        reports = await self.exec_client.generate_position_status_reports(
            command=GeneratePositionStatusReports(
                instrument_id=None,
                start=None,
                end=None,
                command_id=TestIdStubs.uuid(),
                ts_init=0,
            ),
        )

        assert len(reports) == 1
        assert reports[0].instrument_id == ADAUSDT_BINANCE.id
        assert reports[0].quantity == ADAUSDT_BINANCE.make_qty("12.5", round_down=True)

    @pytest.mark.asyncio
    async def test_generate_position_status_reports_excludes_stablecoin_base_currencies(
        self,
    ):
        # Stablecoin balances (USDC, USDT, BUSD, FDUSD, DAI, TUSD, USDP, USD)
        # are cash, not positions. They must never be emitted as
        # PositionStatusReports — emitting them caused the 2026-04-30
        # production incident where USDC=5000 and USDTUSD=3338 were adopted
        # as positions on ns4dca_ctl_binance_nt. See nautilus_core/PATCHES.md.
        usdc_usdt = CurrencyPair(
            instrument_id=InstrumentId(Symbol("USDCUSDT"), Venue("BINANCE")),
            raw_symbol=Symbol("USDCUSDT"),
            base_currency=USDC,
            quote_currency=USDT,
            price_precision=4,
            size_precision=2,
            price_increment=Price(0.0001, precision=4),
            size_increment=Quantity(0.01, precision=2),
            lot_size=Quantity(0.01, precision=2),
            max_quantity=Quantity(900_000, precision=2),
            min_quantity=Quantity(0.01, precision=2),
            max_notional=None,
            min_notional=Money(0.00010000, USDT),
            max_price=Price(1000, precision=4),
            min_price=Price(1e-8, precision=4),
            margin_init=Decimal(0),
            margin_maint=Decimal(0),
            maker_fee=Decimal("0.0010"),
            taker_fee=Decimal("0.0010"),
            ts_event=0,
            ts_init=0,
        )

        self.cache.add_instrument(ETHUSDT_BINANCE)
        self.cache.add_instrument(usdc_usdt)
        self.provider.get_all = lambda: {
            ETHUSDT_BINANCE.id: ETHUSDT_BINANCE,
            usdc_usdt.id: usdc_usdt,
        }
        self.exec_client._spot_http_account.query_spot_account_info = AsyncMock(
            return_value=self._spot_account_info(
                ("ETH", "0.50", "0"),
                ("USDC", "5000", "0"),
                ("USDT", "1000", "0"),
            ),
        )

        reports = await self.exec_client.generate_position_status_reports(
            command=GeneratePositionStatusReports(
                instrument_id=None,
                start=None,
                end=None,
                command_id=TestIdStubs.uuid(),
                ts_init=0,
            ),
        )

        emitted_ids = {report.instrument_id for report in reports}
        assert ETHUSDT_BINANCE.id in emitted_ids, (
            "ETH/USDT must still be reported (non-stablecoin base)"
        )
        assert usdc_usdt.id not in emitted_ids, (
            "USDC/USDT must NOT be reported — USDC is a stablecoin (cash, not position)"
        )

    @pytest.mark.asyncio
    async def test_submit_unsupported_order_logs_error(self, mocker):
        # Arrange
        mock_send_request = mocker.patch(
            target="nautilus_trader.adapters.binance.http.client.BinanceHttpClient.send_request",
        )

        order = self.strategy.order_factory.market_to_limit(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.BUY,
            quantity=Quantity.from_int(10),
        )
        self.cache.add_order(order, None)

        submit_order = SubmitOrder(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            position_id=None,
            order=order,
            command_id=UUID4(),
            ts_init=0,
        )

        # Act
        self.exec_client.submit_order(submit_order)
        await asyncio.sleep(0.3)

        # Assert
        assert mock_send_request.call_args is None

    @pytest.mark.asyncio
    async def test_submit_market_order(self, mocker):
        # Arrange
        mock_send_request = mocker.patch(
            target="nautilus_trader.adapters.binance.http.client.BinanceHttpClient.send_request",
        )

        order = self.strategy.order_factory.market(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.BUY,
            quantity=Quantity.from_int(1),
        )
        self.cache.add_order(order, None)

        submit_order = SubmitOrder(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            position_id=None,
            order=order,
            command_id=UUID4(),
            ts_init=0,
        )

        # Act
        self.exec_client.submit_order(submit_order)
        await eventually(lambda: mock_send_request.call_args)

        # Assert
        request = mock_send_request.call_args
        assert request[0][0] == HttpMethod.POST
        assert request[0][1] == "/api/v3/order"
        assert request[1]["payload"]["symbol"] == "ETHUSDT"
        assert request[1]["payload"]["type"] == "MARKET"
        assert request[1]["payload"]["side"] == "BUY"
        assert request[1]["payload"]["quantity"] == "1"
        assert request[1]["payload"]["newClientOrderId"] is not None
        assert request[1]["payload"]["recvWindow"] == "5000"

    @pytest.mark.asyncio
    async def test_submit_limit_order(self, mocker):
        # Arrange
        mock_send_request = mocker.patch(
            target="nautilus_trader.adapters.binance.http.client.BinanceHttpClient.send_request",
        )

        order = self.strategy.order_factory.limit(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.BUY,
            quantity=Quantity.from_int(10),
            price=Price.from_str("10050.80"),
        )
        self.cache.add_order(order, None)

        submit_order = SubmitOrder(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            position_id=None,
            order=order,
            command_id=UUID4(),
            ts_init=0,
        )

        # Act
        self.exec_client.submit_order(submit_order)
        await eventually(lambda: mock_send_request.call_args)

        # Assert
        request = mock_send_request.call_args
        assert request[0][0] == HttpMethod.POST
        assert request[0][1] == "/api/v3/order"
        assert request[1]["payload"]["symbol"] == "ETHUSDT"
        assert request[1]["payload"]["side"] == "BUY"
        assert request[1]["payload"]["type"] == "LIMIT"
        assert request[1]["payload"]["quantity"] == "10"
        assert request[1]["payload"]["newClientOrderId"] is not None
        assert request[1]["payload"]["recvWindow"] == "5000"
        assert request[1]["payload"]["signature"] is not None

    @pytest.mark.asyncio
    async def test_submit_limit_order_with_price_match_denied(self, mocker):
        # Arrange
        mock_send_request = mocker.patch(
            target="nautilus_trader.adapters.binance.http.client.BinanceHttpClient.send_request",
        )
        mock_generate_denied = mocker.patch.object(self.exec_client, "generate_order_denied")

        order = self.strategy.order_factory.limit(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.BUY,
            quantity=Quantity.from_int(10),
            price=Price.from_str("10050.80"),
        )
        self.cache.add_order(order, None)

        submit_order = SubmitOrder(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            position_id=None,
            order=order,
            command_id=UUID4(),
            ts_init=0,
            params={"price_match": "QUEUE"},
        )

        # Act
        self.exec_client.submit_order(submit_order)
        await eventually(lambda: mock_generate_denied.called)

        # Assert
        mock_send_request.assert_not_called()
        mock_generate_denied.assert_called_once()
        reason = mock_generate_denied.call_args.kwargs["reason"]
        assert "only supported for Binance futures" in reason

    @pytest.mark.asyncio
    async def test_submit_stop_limit_order(self, mocker):
        # Arrange
        mock_send_request = mocker.patch(
            target="nautilus_trader.adapters.binance.http.client.BinanceHttpClient.send_request",
        )

        order = self.strategy.order_factory.stop_limit(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.BUY,
            quantity=Quantity.from_int(10),
            price=Price.from_str("10050.80"),
            trigger_price=Price.from_str("10050.00"),
        )
        self.cache.add_order(order, None)

        submit_order = SubmitOrder(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            position_id=None,
            order=order,
            command_id=UUID4(),
            ts_init=0,
        )

        # Act
        self.exec_client.submit_order(submit_order)
        await eventually(lambda: mock_send_request.call_args)

        # Assert
        request = mock_send_request.call_args
        assert request[0][0] == HttpMethod.POST
        assert request[0][1] == "/api/v3/order"
        assert request[1]["payload"]["symbol"] == "ETHUSDT"
        assert request[1]["payload"]["side"] == "BUY"
        assert request[1]["payload"]["type"] == "STOP_LOSS_LIMIT"
        assert request[1]["payload"]["timeInForce"] == "GTC"
        assert request[1]["payload"]["quantity"] == "10"
        assert request[1]["payload"]["price"] == "10050.80"
        assert request[1]["payload"]["newClientOrderId"] is not None
        assert request[1]["payload"]["stopPrice"] == "10050.00"
        assert request[1]["payload"]["recvWindow"] == "5000"
        assert request[1]["payload"]["signature"] is not None

    @pytest.mark.asyncio
    async def test_submit_limit_if_touched_order(self, mocker):
        # Arrange
        mock_send_request = mocker.patch(
            target="nautilus_trader.adapters.binance.http.client.BinanceHttpClient.send_request",
        )

        order = self.strategy.order_factory.limit_if_touched(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.SELL,
            quantity=Quantity.from_int(10),
            price=Price.from_str("10100.00"),
            trigger_price=Price.from_str("10099.00"),
        )
        self.cache.add_order(order, None)

        submit_order = SubmitOrder(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            position_id=None,
            order=order,
            command_id=UUID4(),
            ts_init=0,
        )

        # Act
        self.exec_client.submit_order(submit_order)
        await eventually(lambda: mock_send_request.call_args)

        # Assert
        request = mock_send_request.call_args
        assert request[0][0] == HttpMethod.POST
        assert request[0][1] == "/api/v3/order"
        assert request[1]["payload"]["symbol"] == "ETHUSDT"
        assert request[1]["payload"]["side"] == "SELL"
        assert request[1]["payload"]["type"] == "TAKE_PROFIT_LIMIT"
        assert request[1]["payload"]["timeInForce"] == "GTC"
        assert request[1]["payload"]["quantity"] == "10"
        assert request[1]["payload"]["price"] == "10100.00"
        assert request[1]["payload"]["newClientOrderId"] is not None
        assert request[1]["payload"]["stopPrice"] == "10099.00"
        assert request[1]["payload"]["recvWindow"] == "5000"
        assert request[1]["payload"]["signature"] is not None

    @pytest.mark.asyncio
    async def test_query_order(self, mocker):
        # Arrange
        mock_query_order = mocker.patch(
            target="nautilus_trader.adapters.binance.spot.execution.BinanceSpotExecutionClient.query_order",
        )

        order = self.strategy.order_factory.limit(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.BUY,
            quantity=Quantity.from_int(10),
            price=Price.from_str("10050.80"),
        )

        # Act
        self.strategy.query_order(order)

        # Assert
        await eventually(lambda: mock_query_order.called)

    @pytest.mark.asyncio
    async def test_cancel_all_orders_with_open_orders_uses_batch_cancel(self, mocker):
        """
        Test that _cancel_all_orders uses batch cancel when strategy owns all orders.
        """
        # Arrange
        mock_cancel_orders_batch = mocker.patch.object(
            self.exec_client,
            "_cancel_orders_batch",
            new_callable=AsyncMock,
        )

        limit_order = self.strategy.order_factory.limit(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.BUY,
            quantity=Quantity.from_int(10),
            price=Price.from_str("3000.00"),
        )
        self.cache.add_order(limit_order, None)
        limit_order.apply(TestEventStubs.order_submitted(limit_order))
        self.cache.update_order(limit_order)
        limit_order.apply(TestEventStubs.order_accepted(limit_order))
        self.cache.update_order(limit_order)

        command = CancelAllOrders(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.NO_ORDER_SIDE,
            command_id=UUID4(),
            ts_init=0,
        )

        # Act
        await self.exec_client._cancel_all_orders(command)

        # Assert
        mock_cancel_orders_batch.assert_called_once()
        assert limit_order in mock_cancel_orders_batch.call_args[0][1]

    @pytest.mark.asyncio
    async def test_cancel_all_orders_with_submitted_orders_uses_batch_cancel(self, mocker):
        """
        Test that _cancel_all_orders includes SUBMITTED (inflight) orders for spot.
        """
        # Arrange
        mock_cancel_orders_batch = mocker.patch.object(
            self.exec_client,
            "_cancel_orders_batch",
            new_callable=AsyncMock,
        )

        limit_order = self.strategy.order_factory.limit(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.BUY,
            quantity=Quantity.from_int(10),
            price=Price.from_str("3000.00"),
        )
        self.cache.add_order(limit_order, None)
        limit_order.apply(TestEventStubs.order_submitted(limit_order))
        self.cache.update_order(limit_order)

        command = CancelAllOrders(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.NO_ORDER_SIDE,
            command_id=UUID4(),
            ts_init=0,
        )

        # Act
        await self.exec_client._cancel_all_orders(command)

        # Assert
        mock_cancel_orders_batch.assert_called_once()
        assert limit_order in mock_cancel_orders_batch.call_args[0][1]

    @pytest.mark.asyncio
    async def test_cancel_all_orders_multi_strategy_uses_individual_cancel(self, mocker):
        """
        Test that _cancel_all_orders falls back to individual cancels when multiple
        strategies have orders for the same instrument.
        """
        # Arrange
        mock_cancel_orders_for_strategy = mocker.patch.object(
            self.exec_client,
            "_cancel_orders_for_strategy",
            new_callable=AsyncMock,
        )
        mock_cancel_orders_batch = mocker.patch.object(
            self.exec_client,
            "_cancel_orders_batch",
            new_callable=AsyncMock,
        )

        strategy_order = self.strategy.order_factory.limit(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.BUY,
            quantity=Quantity.from_int(10),
            price=Price.from_str("3000.00"),
        )
        self.cache.add_order(strategy_order, None)
        strategy_order.apply(TestEventStubs.order_submitted(strategy_order))
        self.cache.update_order(strategy_order)
        strategy_order.apply(TestEventStubs.order_accepted(strategy_order))
        self.cache.update_order(strategy_order)

        other_strategy = Strategy(config=StrategyConfig(strategy_id="other"))
        other_strategy.register(
            trader_id=self.trader_id,
            portfolio=self.portfolio,
            msgbus=self.msgbus,
            cache=self.cache,
            clock=self.clock,
        )
        other_order = other_strategy.order_factory.limit(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.SELL,
            quantity=Quantity.from_int(5),
            price=Price.from_str("3100.00"),
        )
        self.cache.add_order(other_order, None)
        other_order.apply(TestEventStubs.order_submitted(other_order))
        self.cache.update_order(other_order)
        other_order.apply(TestEventStubs.order_accepted(other_order))
        self.cache.update_order(other_order)

        command = CancelAllOrders(
            trader_id=self.trader_id,
            strategy_id=self.strategy.id,
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.NO_ORDER_SIDE,
            command_id=UUID4(),
            ts_init=0,
        )

        # Act
        await self.exec_client._cancel_all_orders(command)

        # Assert - should use individual cancel, not batch
        mock_cancel_orders_for_strategy.assert_called_once()
        mock_cancel_orders_batch.assert_not_called()

    @pytest.mark.asyncio
    async def test_cancel_orders_batch_failure_emits_cancel_rejected(self, mocker):
        """
        Test that batch cancel failure emits OrderCancelRejected for each order.
        """
        # Arrange
        mock_generate_cancel_rejected = mocker.patch.object(
            self.exec_client,
            "generate_order_cancel_rejected",
        )

        limit_order = self.strategy.order_factory.limit(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.BUY,
            quantity=Quantity.from_int(10),
            price=Price.from_str("3000.00"),
        )
        self.cache.add_order(limit_order, None)
        limit_order.apply(TestEventStubs.order_submitted(limit_order))
        self.cache.update_order(limit_order)
        limit_order.apply(TestEventStubs.order_accepted(limit_order))
        self.cache.update_order(limit_order)

        mock_retry_manager = mocker.MagicMock()
        mock_retry_manager.result = False
        mock_retry_manager.message = "Rate limit exceeded"
        mock_retry_manager.run = AsyncMock()

        mocker.patch.object(
            self.exec_client._retry_manager_pool,
            "acquire",
            new_callable=AsyncMock,
            return_value=mock_retry_manager,
        )
        mocker.patch.object(
            self.exec_client._retry_manager_pool,
            "release",
            new_callable=AsyncMock,
        )

        # Act
        await self.exec_client._cancel_orders_batch(
            ETHUSDT_BINANCE.id,
            [limit_order],
        )

        # Assert
        mock_generate_cancel_rejected.assert_called_once()
        call_args = mock_generate_cancel_rejected.call_args
        assert call_args[0][0] == limit_order.strategy_id
        assert call_args[0][1] == limit_order.instrument_id
        assert call_args[0][2] == limit_order.client_order_id
        assert call_args[0][4] == "Rate limit exceeded"

    @pytest.mark.asyncio
    async def test_cancel_orders_batch_unknown_order_does_not_emit_rejected(self, mocker):
        """
        Test that 'Unknown order sent' error does not emit OrderCancelRejected.
        """
        # Arrange
        mock_generate_cancel_rejected = mocker.patch.object(
            self.exec_client,
            "generate_order_cancel_rejected",
        )

        limit_order = self.strategy.order_factory.limit(
            instrument_id=ETHUSDT_BINANCE.id,
            order_side=OrderSide.BUY,
            quantity=Quantity.from_int(10),
            price=Price.from_str("3000.00"),
        )
        self.cache.add_order(limit_order, None)
        limit_order.apply(TestEventStubs.order_submitted(limit_order))
        self.cache.update_order(limit_order)
        limit_order.apply(TestEventStubs.order_accepted(limit_order))
        self.cache.update_order(limit_order)

        mock_retry_manager = mocker.MagicMock()
        mock_retry_manager.result = False
        mock_retry_manager.message = "Unknown order sent"
        mock_retry_manager.run = AsyncMock()

        mocker.patch.object(
            self.exec_client._retry_manager_pool,
            "acquire",
            new_callable=AsyncMock,
            return_value=mock_retry_manager,
        )
        mocker.patch.object(
            self.exec_client._retry_manager_pool,
            "release",
            new_callable=AsyncMock,
        )

        # Act
        await self.exec_client._cancel_orders_batch(
            ETHUSDT_BINANCE.id,
            [limit_order],
        )

        # Assert
        mock_generate_cancel_rejected.assert_not_called()
