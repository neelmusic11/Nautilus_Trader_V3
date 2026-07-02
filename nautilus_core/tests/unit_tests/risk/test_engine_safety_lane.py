# -------------------------------------------------------------------------------------------------
#  Phase I (I-1b) — never-drop safety lane for the order-submit throttle.
#
#  "safety"-tagged protective/exit orders route to a dedicated BUFFERING throttler
#  (delay-never-drop) so they are NEVER denied by the order-submit rate limit,
#  while untagged orders still drop on the standard lane. Runs against the
#  COMPILED engine (the recompile is the gate for this suite).
# -------------------------------------------------------------------------------------------------

from nautilus_trader.common.component import MessageBus
from nautilus_trader.common.component import TestClock
from nautilus_trader.config import ExecEngineConfig
from nautilus_trader.config import RiskEngineConfig
from nautilus_trader.core.uuid import UUID4
from nautilus_trader.execution.engine import ExecutionEngine
from nautilus_trader.execution.messages import SubmitOrder
from nautilus_trader.execution.messages import SubmitOrderList
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.enums import AccountType
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.enums import OrderStatus
from nautilus_trader.model.enums import TradingState
from nautilus_trader.model.identifiers import ClientId
from nautilus_trader.model.identifiers import OrderListId
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Quantity
from nautilus_trader.model.orders.list import OrderList
from nautilus_trader.portfolio.portfolio import Portfolio
from nautilus_trader.risk.engine import RiskEngine
from nautilus_trader.test_kit.mocks.exec_clients import MockExecutionClient
from nautilus_trader.test_kit.providers import TestInstrumentProvider
from nautilus_trader.test_kit.stubs.component import TestComponentStubs
from nautilus_trader.test_kit.stubs.data import TestDataStubs
from nautilus_trader.test_kit.stubs.events import TestEventStubs
from nautilus_trader.test_kit.stubs.identifiers import TestIdStubs
from nautilus_trader.trading.strategy import Strategy


_AUDUSD_SIM = TestInstrumentProvider.default_fx_ccy("AUD/USD")
_ONE_SEC_NS = 1_000_000_000


class TestRiskEngineSafetyLane:
    def setup(self):
        self.clock = TestClock()
        self.trader_id = TestIdStubs.trader_id()
        self.venue = Venue("SIM")
        self.msgbus = MessageBus(trader_id=self.trader_id, clock=self.clock)
        self.cache = TestComponentStubs.cache()
        self.portfolio = Portfolio(msgbus=self.msgbus, cache=self.cache, clock=self.clock)
        self.exec_engine = ExecutionEngine(
            msgbus=self.msgbus, cache=self.cache, clock=self.clock,
            config=ExecEngineConfig(debug=True),
        )
        self.exec_client = MockExecutionClient(
            client_id=ClientId(self.venue.value), venue=self.venue,
            account_type=AccountType.CASH, base_currency=USD,
            msgbus=self.msgbus, cache=self.cache, clock=self.clock,
        )
        self.exec_engine.register_client(self.exec_client)
        self.portfolio.update_account(TestEventStubs.cash_account_state())
        self.cache.add_quote_tick(TestDataStubs.quote_tick(instrument=_AUDUSD_SIM))
        self.exec_engine.start()

    def _risk_engine(self, **risk_kwargs) -> RiskEngine:
        return RiskEngine(
            portfolio=self.portfolio, msgbus=self.msgbus, cache=self.cache,
            clock=self.clock, config=RiskEngineConfig(debug=True, **risk_kwargs),
        )

    def _strategy(self) -> Strategy:
        s = Strategy()
        s.register(
            trader_id=self.trader_id, portfolio=self.portfolio,
            msgbus=self.msgbus, cache=self.cache, clock=self.clock,
        )
        return s

    def _mkt(self, strategy, *, tags=None, reduce_only=False):
        return strategy.order_factory.market(
            _AUDUSD_SIM.id, OrderSide.BUY, Quantity.from_int(100_000),
            reduce_only=reduce_only, tags=tags,
        )

    def _submit(self, re, strategy, order):
        re.execute(SubmitOrder(
            trader_id=self.trader_id, strategy_id=strategy.id, position_id=None,
            order=order, command_id=UUID4(), ts_init=self.clock.timestamp_ns(),
        ))

    def _advance(self, secs):
        self.clock.advance_time(self.clock.timestamp_ns() + secs * _ONE_SEC_NS)

    # ── config defaults ──────────────────────────────────────────────────────
    def test_config_defaults_present(self):
        cfg = RiskEngineConfig()
        assert cfg.max_order_submit_safety_rate == "50/00:00:01"
        assert cfg.throttle_exempt_reduce_only is False

    # ── regression: standard lane still DROPS untagged over-rate orders ───────
    def test_untagged_order_denied_when_standard_lane_saturated(self):
        re = self._risk_engine(max_order_submit_rate="2/00:00:01")
        strat = self._strategy()
        last = None
        for _ in range(5):  # 2/s cap, frozen clock → 3rd+ dropped synchronously
            last = self._mkt(strat)
            self._submit(re, strat, last)
        assert last.status == OrderStatus.DENIED

    # ── CORE: safety orders are BUFFERED (qsize grows), NEVER denied ──────────
    def test_safety_order_buffered_not_denied_when_over_rate(self):
        re = self._risk_engine(
            max_order_submit_rate="2/00:00:01",
            max_order_submit_safety_rate="2/00:00:01",  # tight so we actually buffer
        )
        strat = self._strategy()
        orders = []
        for _ in range(5):  # 2 pass immediately, 3 buffer (frozen clock)
            o = self._mkt(strat, tags=["safety"])
            self._submit(re, strat, o)
            orders.append(o)
        assert all(o.status != OrderStatus.DENIED for o in orders)  # never dropped
        assert re._order_submit_safety_throttler.qsize > 0          # genuinely buffered

    # ── CORE: buffered safety orders DRAIN to execution after time advances ───
    def test_safety_buffer_drains_after_clock_advance(self):
        re = self._risk_engine(
            max_order_submit_rate="2/00:00:01",
            max_order_submit_safety_rate="2/00:00:01",
        )
        strat = self._strategy()
        for _ in range(5):
            self._submit(re, strat, self._mkt(strat, tags=["safety"]))
        assert re._order_submit_safety_throttler.qsize > 0
        self._advance(10)  # past several intervals → drain
        assert re._order_submit_safety_throttler.qsize == 0
        assert all(
            o.status != OrderStatus.DENIED
            for o in self.cache.orders(strategy_id=strat.id)
        )

    # ── L1: backlog alert is edge-triggered (fires once, re-arms on full drain)
    def test_backlog_alert_edge_triggered(self):
        re = self._risk_engine(max_order_submit_safety_rate="1/00:00:01")
        strat = self._strategy()
        assert re._safety_backlog_alerted is False
        for _ in range(110):  # 1 sent, 109 buffered → qsize crosses 100
            self._submit(re, strat, self._mkt(strat, tags=["safety"]))
        assert re._order_submit_safety_throttler.qsize > 100
        assert re._safety_backlog_alerted is True   # fired on crossing
        self._advance(200)                          # fully drain
        assert re._order_submit_safety_throttler.qsize == 0
        assert re._safety_backlog_alerted is False  # re-armed only after qsize==0

    # ── state: safety orders still obey HALTED (lane changes throttle only) ───
    def test_safety_order_denied_when_halted(self):
        re = self._risk_engine()
        re.set_trading_state(TradingState.HALTED)
        strat = self._strategy()
        o = self._mkt(strat, tags=["safety"])
        self._submit(re, strat, o)
        assert o.status == OrderStatus.DENIED  # HALTED denies regardless of lane

    # ── SubmitOrderList: a list with any safety leg takes the never-drop lane ──
    def test_order_list_with_safety_leg_not_denied_when_over_rate(self):
        re = self._risk_engine(
            max_order_submit_rate="1/00:00:01",
            max_order_submit_safety_rate="50/00:00:01",
        )
        strat = self._strategy()
        # Saturate the standard lane first so a non-safety list would drop.
        self._submit(re, strat, self._mkt(strat))
        self._submit(re, strat, self._mkt(strat))
        o1 = self._mkt(strat, tags=["safety"])
        o2 = self._mkt(strat)
        olist = OrderList(OrderListId("OL-1"), [o1, o2])
        re.execute(SubmitOrderList(
            trader_id=self.trader_id, strategy_id=strat.id, order_list=olist,
            position_id=None, command_id=UUID4(), ts_init=self.clock.timestamp_ns(),
        ))
        assert o1.status != OrderStatus.DENIED
        assert o2.status != OrderStatus.DENIED  # whole list rides the safety lane

    # ── knob OFF (default): untagged order still drops (no over-exemption) ─────
    def test_knob_off_untagged_still_drops(self):
        re = self._risk_engine(max_order_submit_rate="2/00:00:01")  # knob defaults False
        strat = self._strategy()
        last = None
        for _ in range(5):
            last = self._mkt(strat)  # untagged, not reduce_only
            self._submit(re, strat, last)
        assert last.status == OrderStatus.DENIED  # standard lane unchanged
