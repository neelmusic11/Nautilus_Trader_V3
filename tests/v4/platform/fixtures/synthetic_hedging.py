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
    cached_instruments: tuple[str, ...]

    def account_coverage(self, run, expected):
        """Compare the native cut to the separate two-leg synthetic account script."""
        from ntv4.validation.canonical import canonical_json_bytes, load_json_strict
        from tests.v4.platform.fixtures.synthetic_accounting import _hash
        from tests.v4.platform.test_restart_state import reconciler

        if type(self.cached_instruments) is not tuple or any(
            type(key) is not str for key in self.cached_instruments
        ):
            raise ValueError("invalid native cache inventory")
        self.stop_inventory(run)
        account, = run.native_accounting
        if canonical_json_bytes([dict(account)]) != canonical_json_bytes(
            load_json_strict(run.summary_bytes)["native_accounting"]
        ):
            raise ValueError("detached native account")
        # The projections omit leg account IDs. Check the original
        # orders, their post-initialization events and both position histories.
        orders = self.orders + tuple(order for order, _ in self.resting)
        owners = [*orders, *self.positions]
        for order in orders:
            owners.extend(order.events[1:])
        for position in self.positions:
            owners.extend(position.events)
        if any(str(item.account_id) != account["account_id"] for item in owners):
            raise ValueError("foreign native account")
        context = dict(account_uid=account["account_id"], account_mode="HEDGING",
                       generation=run.summary_sha256)
        pages = []
        for stream, rows, key in (
            ("account", run.native_accounting, "account_id"),
            ("orders", run.orders, "venue_order_id"),
            ("fills", run.fills, "trade_id"),
            ("positions", run.positions, "position_id"),
            ("protection", _stop_links(self.resting), "client_order_id"),
        ):
            records = []
            for row in rows:
                record = dict(identity=row[key], report_sha256=_hash(dict(row)))
                if stream != "account":
                    record["instrument_id"] = (
                        str(self.instrument.id) if stream == "protection" else row["instrument_id"]
                    )
                records.append(record)
            pages.append(dict(
                **context, stream=stream, authority="nautilus_trader", records=records,
                watermark=stream + ":" + self.generation, page_index=0, page_count=1,
            ))
        return reconciler.evaluate_reconciliation_completeness(
            **context, pages=pages, retry_counts={p["stream"]: 0 for p in pages},
            account_inventory=dict(
                source="independent_account", complete=True, account_uid="XEUR-001",
                account_mode="HEDGING", selected_instruments=["ALPHAUSDT-PERP.XEUR"],
                generation="4b2ddd19876586656a0412edcc22a29c59e82f5fdd0e4beb40980ab1f87690f6",
                cached_instruments=list(self.cached_instruments), reports=expected,
            ),
        )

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
            tuple(sorted(str(key) for key in cache.instrument_ids())),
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


def expected_hedge_reports():
    """Fixed two-leg account script; never consume the run or its native reports."""
    from tests.v4.platform.fixtures.synthetic_accounting import _hash

    market = "ALPHAUSDT-PERP.XEUR"
    quantity = "1.000000"
    price = float(100).hex()
    reports = {s: [] for s in ("account", "orders", "fills", "positions", "protection")}

    def add(stream, identity, **content):
        record = dict(identity=identity, report_sha256=_hash(content))
        if stream != "account":
            record["instrument_id"] = market
        reports[stream].append(record)

    add("account", "XEUR-001", account_id="XEUR-001", account_type="MARGIN", event_count=5,
        balances=[dict(currency="USDT", free="389.80000000 USDT",
                       locked="10.00000000 USDT", total="399.80000000 USDT")],
        commissions=[dict(currency="USDT", money="0.20000000 USDT")])
    for i, side, leg, trigger in ((1, "BUY", "LONG", "80.00"), (2, "SELL", "SHORT", "120.00")):
        opened = str(i * 300_000_000_000)
        position = f"XEUR-1-00{i}"
        trade = f"XEUR-1-00{2 * i}"
        client = f"O-19700101-00{i * 5:02d}00-001-000-{i}"
        protective = f"O-19700101-001500-001-000-{i + 2}"
        stop = f"XEUR-1-00{i + 2}"
        add("orders", position, venue_order_id=position, client_order_id=client,
            position_id=position, instrument_id=market, order_type="MARKET",
            order_side=side, time_in_force="IOC", quantity=quantity, filled_quantity=quantity,
            average_price=price, order_status="FILLED", ts_init_ns=opened, ts_last_ns=opened,
            terminal_event_type=None, terminal_reason=None)
        add("fills", trade, trade_id=trade, instrument_id=market, position_id=position,
            client_order_id=client, venue_order_id=position, liquidity_side="TAKER",
            last_price="100.00", last_quantity=quantity, commission="0.10000000 USDT",
            order_side=side, ts_event_ns=opened)
        add("positions", position, position_id=position, instrument_id=market, side=leg,
            quantity=quantity, average_open_price=price, average_close_price=None,
            realized_pnl="-0.10000000 USDT", ts_opened_ns=opened, ts_closed_ns=None)
        add("orders", stop, venue_order_id=stop, client_order_id=protective,
            position_id=None, instrument_id=market, order_type="STOP_MARKET",
            order_side="SELL" if side == "BUY" else "BUY", time_in_force="GTC",
            quantity=quantity, filled_quantity="0.000000", average_price=float(0).hex(),
            order_status="ACCEPTED", ts_init_ns="900000000000", ts_last_ns="900000000000",
            terminal_event_type=None, terminal_reason=None)
        add("protection", protective, client_order_id=protective, position_id=position,
            reduce_only=True, trigger_price=trigger)
    return reports


def hedge_gross_inputs(run, executions, capture, price):
    """Fixed PF11 arithmetic example, not venue collateral or admission."""
    from nui.sdk import pnl_calculator as pnl
    from tests.v4.platform.fixtures.synthetic_accounting import _hash, ledger

    coverage = capture.account_coverage(run, expected_hedge_reports())
    if coverage["account_coverage_complete"] is not True:
        raise ValueError("incomplete synthetic hedge account")
    if len(capture.resting) != 2 or any(
        not stop.is_reduce_only or not stop.is_open for stop, _ in capture.resting
    ):
        raise ValueError("expected both native reduce-only stops")
    rows = hedge_fee_journal(run, executions, capture)
    rebuilt = ledger.rebuild_projection(e for _, fee, owned in rows for e in (fee, owned))
    generation, owner = run.summary_sha256, "_HedgeActor-000"
    facts = tuple(pnl.JournalFact(
        fee.idempotency_key, fee.source_identity, proof.strategy_id, fee.event_type,
        fee.amount, fee.asset, fee.event_time_ms, fee.source_payload_hash, generation,
    ) for proof, fee, _ in rows)

    # The two protective stops are not increases. Supply a distinct
    # synthetic mark and one proposal at the later stop observation.
    at = max(stop.ts_last for stop, _ in capture.resting) // 1_000_000
    mark = pnl.ValuationEvidence(
        "ALPHA", "USDT", Decimal("106.70"), at, at, "pf11-mark",
        _hash({"price": "106.70", "at": at}), generation,
    )
    entries = {fill["position_id"]: Decimal(fill["last_price"]) for fill in run.fills}
    positions = tuple(pnl.PositionMark(
        leg["position_id"], owner, leg["instrument_id"], "ALPHA", leg["side"],
        Decimal(leg["quantity"]), entries[leg["position_id"]], mark.price, "USDT", mark,
    ) for leg in run.positions)
    wallet, = run.native_accounting
    balance, = wallet["balances"]
    capital = pnl.CapitalSnapshot(
        Decimal(400), Decimal(balance["total"].split()[0]), Decimal(balance["locked"].split()[0]),
        at, wallet["account_id"], _hash(dict(wallet)), generation,
    )
    request = pnl.CalculatorInput(at, rebuilt.content_hash, generation, facts, positions, capital)

    policy = pnl.PolicyCut(
        wallet["account_id"], "pf11-hedge", owner, _hash([owner, wallet["account_id"], "HEDGING"]),
        _hash([fee.content_hash for _, fee, _ in rows]), generation, rebuilt.content_hash, at,
        "pf11-example", _hash(["400", "1200", "3"]), _hash(["pf11-hedge", "399.80"]),
    )
    # Separate fixed policy inputs, not inferred from wallet or free balance.
    checkpoint = pnl.EntitlementCheckpoint(policy, Decimal("399.80"), Decimal(400), True)
    limits = pnl.GrossLimits(checkpoint, Decimal(1200), Decimal(3))
    funds = pnl.NormalizedCollateral(
        policy, at, "USDT", Decimal("389.80"), includes_unrealized=True,
        treasury_reconciled=True, liabilities_covered=True, margin_covered=True,
        holds_covered=True, eligibility_covered=True, suspense_resolved=True,
        conversions_complete=True, pending_orders_complete=True, conflict_free=True, complete=True,
    )
    proposal = pnl.PendingIncrease(
        "proposal", None, str(capture.instrument.id), Decimal(8), Decimal(price),
        True, at, generation, "pf11-increase",
    )
    return request, dict(
        expected=policy, collateral=funds, limits=limits, pending=(proposal,),
        proposed_client_id="proposal", inventory_complete=True,
        expected_collateral_sha256="25b6fda032aaf4fa3dac6b4eac81e9b1d934c5b5ac4f109f392d4cd5518a7b2d",
        expected_limits_sha256="a934af19594da1fba18bf33e660bfae62038386269fb3336aaa3c4040d0643ae",
        expected_exposure_sha256={
            "119.49": "804f7b413579e5b8dd182127cdd05f7edc5d24f1c0d12808d64299a8c424cf4a",
            "119.50": "49242a242a96a6675224d8029772460124d9657a38313a268c9e2b575e16c3b3",
            "119.51": "0fef970638e6af7904fd427ef2fd87feed973b98235b30e025e02661ed135083",
        }[price],
    )
