"""Offline PF11.1 opposing-leg fixture; the native engine owns all positions."""

from dataclasses import dataclass, replace
from decimal import Decimal

from nautilus_trader.model.enums import OrderSide, TimeInForce
from nautilus_trader.model.events import OrderFilled
from nautilus_trader.model.identifiers import InstrumentId, Symbol
from nautilus_trader.model.instruments import CryptoPerpetual
from nautilus_trader.model.objects import Currency, Price, Quantity

from ntv4.validation.contracts import InputOrderRule, InstrumentSelector, MarketType
from ntv4.validation.simulation import DeterministicSimulationRunner, SimulationInput
from nui.sdk.execution_events import from_native_event
from tests.v4.platform import test_synthetic_native_execution as native
from tests.v4.platform.fixtures.synthetic_order_actor import VENUE, SyntheticOrderActor, synthetic_bar


SYMBOL = "ALPHAUSDT-PERP"
STREAM = "synthetic_usdt_perpetual_5m"


def _instrument():
    usdt = Currency.from_str("USDT")
    step = Quantity.from_str("0.000001")
    return CryptoPerpetual(
        instrument_id=InstrumentId(Symbol(SYMBOL), VENUE),
        raw_symbol=Symbol(SYMBOL),
        base_currency=Currency.from_str("ALPHA"),
        quote_currency=usdt,
        settlement_currency=usdt,
        is_inverse=False,
        price_precision=2,
        size_precision=6,
        price_increment=Price.from_str("0.01"),
        size_increment=step,
        lot_size=step,
        min_quantity=step,
        margin_init=Decimal("0.1"),
        margin_maint=Decimal("0.05"),
        maker_fee=Decimal("0.001"),
        taker_fee=Decimal("0.001"),
        ts_event=0,
        ts_init=0,
    )


def _runner():
    # Reuse the native fixture's deterministic fill, fee, latency and risk settings.
    base = native._data_requirements()
    selector = InstrumentSelector.create(
        instrument_key=SYMBOL,
        roles=base.instrument_selectors[0].roles,
        selector_schema_version=base.instrument_selectors[0].selector_schema_version,
        selector_payload={"instrument_code": SYMBOL},
    )
    data = replace(
        base,
        market_type=MarketType.FUTURES,
        instrument_selectors=(selector,),
        streams=(replace(base.streams[0], stream_id=STREAM, instrument_key=SYMBOL),),
        warmup=(replace(base.warmup[0], stream_id=STREAM),),
    )
    settings = native._simulation_requirements(data)
    requirements = replace(
        settings,
        account=replace(settings.account, oms_type="HEDGING", account_type="MARGIN", base_currency="USDT"),
        input_order=(InputOrderRule(stream_id=STREAM, priority=0),),
    )
    return DeterministicSimulationRunner(requirements, data)


def _fill(order):
    fills = [event for event in order.events if isinstance(event, OrderFilled)]
    if len(fills) != 1 or fills[0].position_id is None:
        raise ValueError("expected a unique native fill with a leg identity")
    return fills[0]


class _HedgeActor(SyntheticOrderActor):
    """Open opposite legs, then either reduce one or place native stops."""

    def __init__(self, bar_type, reduce_leg, protect):
        super().__init__(bar_type, bar_type.instrument_id, "1.000000")
        self.reduce_leg = reduce_leg
        self.submitted = []
        self.protect = protect

    def on_bar(self, bar):
        position_id = None
        if len(self.submitted) < 2:
            side = OrderSide.BUY if not self.submitted else OrderSide.SELL
        elif self.protect:
            for leg in self.protect:
                long = leg == "LONG"
                fill = _fill(self.submitted[0 if long else 1])
                stop = self.order_factory.stop_market(
                    instrument_id=self.target_instrument_id,
                    order_side=OrderSide.SELL if long else OrderSide.BUY,
                    quantity=fill.last_qty,
                    trigger_price=Price.from_str("80.00" if long else "120.00"),
                    reduce_only=True,
                )
                self.submit_order(stop, position_id=fill.position_id)
            self.protect = ()
            return
        elif len(self.submitted) == 2 and self.reduce_leg:
            long_id, short_id = (_fill(order).position_id for order in self.submitted)
            if long_id == short_id:
                raise ValueError("native leg identities must differ")
            position_id = long_id if self.reduce_leg == "LONG" else short_id
            side = OrderSide.SELL if self.reduce_leg == "LONG" else OrderSide.BUY
        else:
            return
        order = self.order_factory.market(
            instrument_id=self.target_instrument_id,
            order_side=side,
            quantity=Quantity.from_str("0.250000" if position_id is not None else self.quantity),
            time_in_force=TimeInForce.IOC,
            reduce_only=position_id is not None,
        )
        self.submitted.append(order)
        self.submit_order(order, position_id=position_id)


def _resting(cache):
    return tuple(
        (order, cache.position_for_order(order.client_order_id))
        for order in sorted(cache.orders_open(), key=lambda o: str(o.client_order_id))
    )


def _stop_links(resting):
    links = []
    for order, pos in resting:
        if (
            pos is None or not pos.is_open or not order.is_open
            or order.order_type.name != "STOP_MARKET" or not order.is_reduce_only
            or order.status.name != "ACCEPTED" or order.venue_order_id is None
            or order.strategy_id != pos.strategy_id or order.account_id != pos.account_id
            or order.instrument_id != pos.instrument_id or order.leaves_qty != pos.quantity
            or order.side.name != ("SELL" if pos.is_long else "BUY")
        ):
            raise ValueError("invalid native stop binding")
        links.append({
            "client_order_id": str(order.client_order_id),
            "position_id": str(pos.id),
            "reduce_only": order.is_reduce_only,
            "trigger_price": str(order.trigger_price),
        })
    return links


def _hedge_projection(actor):
    result = {"reduce_leg": actor.reduce_leg}
    links = _stop_links(_resting(actor.cache))
    if links:
        result["stop_links"] = links
    return result


@dataclass(frozen=True)
class _NativeEvidence:
    instrument: CryptoPerpetual
    orders: tuple
    bypassed: bool
    positions: tuple
    resting: tuple
    generation: str

    def stop_inventory(self, run):
        """Project the native cache cut, not the requested list of legs."""
        from hashlib import sha256
        from types import SimpleNamespace

        from ntv4.validation.canonical import canonical_json_bytes, load_json_strict
        from ntv4.validation.simulation import _project_fills, _project_orders, _project_positions

        # Reuse the runner's projections on the captured native objects. Do
        # not rebuild a position, infer a target or manufacture an order.
        if self.bypassed is not False or any(
            not any(attached is p for p in self.positions) for _, attached in self.resting
        ):
            raise ValueError("detached native stop position")
        orders = self.orders + tuple(order for order, _ in self.resting)
        if (
            len(self.orders) != 2 or any(o.is_reduce_only for o in self.orders)
            or len({o.client_order_id for o in orders}) != len(orders)
            or len({o.venue_order_id for o in orders}) != len(orders)
            or len({p.id for _, p in self.resting}) != len(self.resting)
        ):
            raise ValueError("invalid native stop order inventory")
        fills = [_fill(order) for order in self.orders]
        legs = {p.id: p for p in self.positions if p.is_open}
        if (
            len(self.positions) != 2 or len(legs) != 2
            or {p.side.name for p in legs.values()} != {"LONG", "SHORT"}
            or {f.position_id for f in fills} != set(legs)
            or any(f.last_qty != legs[f.position_id].quantity for f in fills)
        ):
            raise ValueError("incomplete native stop leg inventory")
        links = _stop_links(self.resting)
        cut = SimpleNamespace(cache=SimpleNamespace(orders=lambda: orders, positions=lambda: self.positions))
        summary = load_json_strict(run.summary_bytes)
        if self.generation != run.summary_sha256 or sha256(run.summary_bytes).hexdigest() != self.generation:
            raise ValueError("invalid stop generation")
        for key, project in (
            ("orders", _project_orders), ("fills", _project_fills), ("positions", _project_positions),
        ):
            if list(project(cut)) != summary[key] or list(getattr(run, key)) != summary[key]:
                raise ValueError("detached stop inventory")
        expected = {"reduce_leg": None}
        if links:
            expected["stop_links"] = links
        if not (
            canonical_json_bytes(dict(run.actor_projection))
            == canonical_json_bytes(summary["actor_projection"])
            == canonical_json_bytes(expected)
        ):
            raise ValueError("detached stop links")
        return {
            "native_positions": [
                {"native_id": str(p.id), "status": "OPEN"} for p in self.positions if p.is_open
            ],
            "native_protection": [
                {"native_id": str(order.client_order_id), "position_native_id": str(position.id),
                 "status": order.status.name}
                for order, position in self.resting
            ],
        }


def hedged_run(reduce_leg, *, protect=()):
    if reduce_leg is not None and (type(reduce_leg) is not str or reduce_leg not in ("LONG", "SHORT")):
        raise ValueError("invalid reduction leg")
    if type(protect) is not tuple or any(
        type(leg) is not str or leg not in ("LONG", "SHORT") for leg in protect
    ) or len(set(protect)) != len(protect) or (protect and reduce_leg is not None):
        raise ValueError("invalid protection legs")
    instrument = _instrument()
    bars = [
        synthetic_bar(instrument, ts_ns=n * 300_000_000_000, volume="20.000000")[1]
        for n in range(1, 5 if protect else 4)
    ]
    actor = _HedgeActor(bars[0].bar_type, reduce_leg, protect)
    runner = _runner()
    try:
        runner.add_instrument(instrument)
        runner.add_inputs(tuple(
            SimulationInput(STREAM, str(instrument.id), i, bar) for i, bar in enumerate(bars)
        ))
        result = runner.run(
            actor,
            actor_projection=_hedge_projection,
            strategy_local_accounting=lambda _: {},
        )
        cache = runner.engine.cache
        # The actor tracks market orders only. Include executed stops from
        # the native cache, never an accepted but still resting order.
        stops = sorted(
            (o for o in cache.orders_closed() if o.order_type.name == "STOP_MARKET"),
            key=lambda o: str(o.client_order_id),
        )
        orders = (*actor.submitted, *stops)
        events = tuple(
            from_native_event(_fill(order), strategy_id=str(actor.id), order=order)
            for order in orders
        )
        resting = _resting(cache)
        return result, events, _NativeEvidence(
            instrument, orders, bool(runner.engine.kernel.risk_engine.is_bypassed),
            tuple(sorted(cache.positions_open(), key=lambda p: str(p.id))), resting, result.summary_sha256,
        )
    finally:
        runner.dispose()


def hedge_fee_journal(run, executions, capture):
    """Tie the fixed synthetic USDT commissions to native fills, not order direction."""
    from hashlib import sha256

    from ntv4.validation.canonical import load_json_strict
    from nui.sdk.accounting_types import FuturesIncomeEvent
    from tests.v4.platform.fixtures.synthetic_accounting import _hash, attribution, ledger

    if sha256(run.summary_bytes).hexdigest() != run.summary_sha256:
        raise ValueError("invalid hedge fee generation")
    summary = load_json_strict(run.summary_bytes)
    if capture.bypassed is not False or any(
        summary[key] != list(getattr(run, key)) for key in ("positions", "fills", "native_accounting")
    ):
        raise ValueError("detached hedge fee evidence")
    count = len(capture.orders)
    if count not in (2, 3) or len(run.fills) != count or len(executions) != count:
        raise ValueError("incomplete hedge fee inventory")
    sides = {p["position_id"]: p["side"] for p in run.positions}
    if len(run.positions) != 2 or set(sides.values()) != {"LONG", "SHORT"}:
        raise ValueError("ambiguous hedge fee leg")

    owner = "_HedgeActor-000"
    rows = []
    trades = set()
    for i, (order, event, row) in enumerate(zip(capture.orders, executions, run.fills, strict=True)):
        fill = _fill(order)
        trade = str(fill.trade_id)
        side = sides.get(str(fill.position_id))
        # The reduction goes in the opposite direction to its opening trade.
        expected_side = "LONG" if (fill.order_side == OrderSide.BUY) != order.is_reduce_only else "SHORT"
        if (
            event != from_native_event(fill, strategy_id=owner, order=order)
            or event.strategy_id != owner or event.attribution_state != "OWNED"
            or event.account_id != "XEUR-001" or event.instrument_id != "ALPHAUSDT-PERP.XEUR"
            or order.is_reduce_only is not (i == 2) or side != expected_side
            or trade in trades or row["trade_id"] != trade
            or row["commission"] != str(fill.commission) or str(fill.commission.currency) != "USDT"
            or row["instrument_id"] != event.instrument_id or row["position_id"] != event.position_id
            or row["venue_order_id"] != event.venue_order_id or row["client_order_id"] != event.client_order_id
            or row["ts_event_ns"] != str(fill.ts_event) or row["order_side"] != fill.order_side.name
            or row["last_price"] != str(fill.last_px) or row["last_quantity"] != str(fill.last_qty)
        ):
            raise ValueError("hedge fee does not match native trade")
        trades.add(trade)
        amount = fill.commission.as_decimal()
        proof = attribution.FillEvidence(
            owner, event.client_order_id, event.venue_order_id, trade, event.instrument_id,
            side, commission_amount=amount, commission_asset="USDT", commission_currency="USDT",
        )
        at = fill.ts_event // 1_000_000
        # Explicit synthetic observation, not signed income or inferred funding.
        source = FuturesIncomeEvent(
            source="synthetic", account_namespace="PF11", income_type="COMMISSION",
            asset="USDT", symbol=SYMBOL, venue_transaction_id=trade,
            venue_identity=f"synthetic:XEUR-001:{SYMBOL}:COMMISSION:{trade}",
            event_time_ms=at, fetched_at_ms=at, amount=amount.copy_negate(),
            raw_payload_hash=_hash(dict(row)), venue_trade_id=trade,
        )
        fee = ledger.futures_income_journal_event(source)
        owned = attribution.attribute_fill(fee, venue_trade_id=source.venue_trade_id, evidence=proof)
        rows.append((proof, fee, owned))

    # All fills in this fixture execute at the same price. The native
    # realized amount for each leg already includes its own commissions.
    for position in run.positions:
        charged = ledger.futures_realized_total(
            fee for proof, fee, _ in rows if proof.position_side == position["side"]
        )
        if (
            position["instrument_id"] != str(capture.instrument.id)
            or position["realized_pnl"] != f"{charged:.8f} USDT"
        ):
            raise ValueError("hedge fee does not reconcile to native leg")

    rebuilt = ledger.rebuild_projection(e for _, fee, owned in rows for e in (fee, owned))
    costs = rebuilt.balance("STRATEGY", owner, "COMMISSION", "USDT", "USDT")
    wallet, = run.native_accounting
    if (
        wallet["account_id"] != "XEUR-001" or wallet["account_type"] != "MARGIN"
        or wallet["commissions"] != [{"currency": "USDT", "money": f"{-costs:.8f} USDT"}]
        or len(wallet["balances"]) != 1 or wallet["balances"][0]["currency"] != "USDT"
        or wallet["balances"][0]["total"] != f"{Decimal(400) + costs:.8f} USDT"
    ):
        raise ValueError("hedge fee wallet mismatch")
    return tuple(rows)
