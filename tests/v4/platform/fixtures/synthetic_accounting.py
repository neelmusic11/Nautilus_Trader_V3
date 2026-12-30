"""Single-order synthetic PF11 harness; never a production evidence adapter."""

from collections.abc import Mapping
from dataclasses import dataclass, field as dataclass_field, fields, is_dataclass
from decimal import Decimal
from hashlib import sha256
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

from nautilus_trader.data.aggregation import BarBuilder
from nautilus_trader.model.data import Bar, QuoteTick
from nautilus_trader.model.events import OrderDenied, OrderFilled

from ntv4.marketdata import readiness
from ntv4.validation.canonical import canonical_json_bytes, load_json_strict
from nui.sdk import pnl_calculator as pnl
from nui.sdk.accounting_types import SpotTradeEvent
from nui.sdk.api_contract import build_projection_envelope
from nui.sdk.execution_events import ExecutionEvent, from_native_event
from tests.v4.platform import test_synthetic_native_execution as native
from tests.v4.platform.fixtures.synthetic_order_actor import SyntheticOrderActor

FX = Decimal("1.02")  # Synthetic, explicitly not parity or a signed observation.
OWNER = "SyntheticOrderActor-000"


def _load(name, directory="ops/accounting-coordinator"):
    path = Path(__file__).resolve().parents[4] / directory / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# Only the pure files: never import the service, its repository or its clients.
with patch.dict(sys.modules):
    ledger = _load("ledger")
    attribution = _load("attribution")

# Private module name prevents attaching a stubbed recovery module to the
# real manager package. The fixture-only CI lane does not need FastAPI.
with patch.dict(sys.modules, {"fastapi": SimpleNamespace(HTTPException=Exception)}):
    _recovery = _load("recovery_ops", "nui/manager")
    evaluate_recovery_replay = _recovery.evaluate_recovery_replay
    evaluate_recovery_episode = _recovery.evaluate_recovery_episode


def _hash(value):
    return sha256(canonical_json_bytes(value)).hexdigest()


@dataclass(frozen=True, slots=True)
class CapturedRun(native.SimulationResult):
    # Keep random native UUIDs outside the deterministic simulation summary.
    executions: tuple[ExecutionEvent, ...]
    spot_inventory: dict
    cached_instruments: tuple[str, ...]


_END = 300_000_000_000
_BINDINGS = {"alpha.quote": native.QUOTE_STREAM_ID, "alpha.bar": native.STREAM_ID}
# Fixed ALPHAUSD.XEUR fixture pins, never derived from the admission candidate.
_CATALOG = "309bb9280ccd8e464a04e29427df904a3985246e42c6c7f6da5fb1351a9d0f82"
_METADATA = "b8f511157f3dca4af9ba7ba26493d055ee5ede2a50f958eec30314f46b39404f"


def _inputs(instrument, quoted):
    _, bar = native.synthetic_bar(instrument, ts_ns=_END)
    inputs = []
    if quoted:
        quote = native.synthetic_quote(instrument, ts_ns=bar.ts_init)
        inputs.append(native.SimulationInput(native.QUOTE_STREAM_ID, str(instrument.id), 0, quote))
    inputs.append(native.SimulationInput(native.STREAM_ID, str(instrument.id), len(inputs), bar))
    return tuple(inputs)


def _feed_identity(data, instrument):
    return dict(
        schema_version=readiness.READINESS_SCHEMA_VERSION,
        fixture_id="pf11.alpha.quote-bar", catalog_id="synthetic.alpha.5m",
        instrument_set_id=str(instrument.id), data_requirements_id=data.requirements_id,
        source_binding_id=data.source_binding_id, provider_adapter_id=data.provider_adapter_id,
        provider_capability_id=data.provider_capability_id,
        dependency_ids=(data.schema_version, "synthetic.alpha.catalog/v1"),
    )


def _check_fixed_point(source, payload, fields):
    # Nautilus formats to the declared precision. A different raw value can
    # otherwise produce identical text and change a fill after admission.
    for field in fields:
        value = getattr(source, field)
        decoded = type(value).from_str(payload[field])
        if (decoded.raw, decoded.precision) != (value.raw, value.precision):
            raise ValueError("lossy fixed-point input")


def _feed_digests(inputs, instrument, data):
    if type(inputs) is not tuple or len(inputs) != 2:
        raise ValueError("expected a quote and bar")
    rows = []
    for item, kind in zip(inputs, (QuoteTick, Bar), strict=True):
        if type(item) is not native.SimulationInput or type(item.data) is not kind:
            raise ValueError("unexpected native input type")
        payload = kind.to_dict(item.data)
        if kind is Bar:
            _check_fixed_point(item.data, payload, ("open", "high", "low", "close", "volume"))
            payload["is_revision"] = item.data.is_revision
        else:
            _check_fixed_point(item.data, payload, ("bid_price", "ask_price", "bid_size", "ask_size"))
        rows.append([item.stream_id, item.instrument_id, item.source_sequence, payload])
    metadata = native.CurrencyPair.to_dict(instrument)
    _check_fixed_point(
        instrument, metadata, ("price_increment", "size_increment", "min_quantity", "multiplier"),
    )
    # CurrencyPair.to_dict records currency codes, but precision changes fees.
    currencies = [
        [c.code, c.precision, c.iso4217, c.name, int(c.currency_type)]
        for c in (instrument.base_currency, instrument.quote_currency)
    ]
    return _hash(rows), _hash({
        "instrument": metadata, "requirements": data.requirements_id, "currencies": currencies,
    })


def feed_case():
    """One synthetic five-minute interval, with the quote sampled at the close."""
    data = native._data_requirements()
    instrument = native.synthetic_instrument()
    inputs = _inputs(instrument, quoted=True)
    catalog, metadata = _feed_digests(inputs, instrument, data)
    return inputs, readiness.DataReadinessEvidence(
        **_feed_identity(data, instrument),
        subscriptions=tuple(
            readiness.SubscriptionEvidence(key, stream, True) for key, stream in _BINDINGS.items()
        ),
        streams=tuple(
            readiness.StreamReadinessEvidence(
                stream_id=item.stream_id, observed_open_ns=(0,), warmup_observations=1,
                settled_through_ns=_END, cursor_previous_next_open_ns=None,
                cursor_next_open_ns=_END, cursor_generation=1, available=True, age_ns=0,
                retained_from_ns=0, retained_through_ns=_END, backfill_requested_open_ns=(),
                backfill_completed_open_ns=(), resumed_from_open_ns=None,
            ) for item in inputs
        ),
        catalog_sha256=catalog, metadata_sha256=metadata, acquisition_state="complete",
        checkpoint_generation=1, storage_available=True, storage_free_bytes=1,
    )


def execute_ready(size, inputs, evidence):
    """Only this fixed, independently checked feed passes through PF2.2."""
    data = native._data_requirements()
    instrument = native.synthetic_instrument()
    warmup = {item.stream_id: item for item in data.warmup}
    request = readiness.DataReadinessRequest(
        **_feed_identity(data, instrument), subscription_ids=tuple(_BINDINGS),
        window_start_ns=0, window_end_exclusive_ns=_END,
        streams=tuple(
            readiness.StreamReadinessRequirement(
                stream.stream_id, int(stream.duration_ns),
                warmup[stream.stream_id].minimum_observations,
                int(warmup[stream.stream_id].max_staleness_ns),
            ) for stream in data.streams
        ),
        finality_policy=readiness.FINALITY_POLICY, retention_start_ns=0, retention_end_ns=_END,
        minimum_free_bytes=1, expected_catalog_sha256=_CATALOG, expected_metadata_sha256=_METADATA,
    )
    try:
        digests = _feed_digests(inputs, instrument, data)
        receipt = readiness.evaluate_data_readiness(request, evidence, subscription_bindings=_BINDINGS)
    except (TypeError, ValueError) as exc:
        raise ValueError("input admission: invalid feed") from exc
    if digests != (_CATALOG, _METADATA) or not receipt.activation_allowed:
        raise ValueError("input admission: mismatched or unready feed")
    return receipt, _capture(size, instrument, inputs)


def execute(size, *, quoted=False):
    instrument = native.synthetic_instrument()
    return _capture(size, instrument, _inputs(instrument, quoted))


def _spot_inventory(size, quoted):
    """Fixed expected account script, built before observing any native results."""
    generations = {
        ("0.250000", False): "2d8c2a5c58754ecf657917a8cfa0fb2101aa2fafdb45f46832afeb89b3823df1",
        ("0.250000", True): "3dd5b027836dbd3b72510c10cb99146c073385ed347ad39d58397151d3f1ee1a",
        ("1.000000", False): "539e2c3bfb290c8188839ec535dc7d328a36af68935c759be17134e13956d034",
        ("1.000000", True): "02a4cf99807155920c13fda3ad15c526f1fc5bfa95d7a0b1c2d62c7e398a5258",
    }
    if (size, quoted) not in generations:
        return {}  # No filled inventory for the native denial scenario.
    full = size == "0.250000"
    filled, fee, cash = ("0.250000", "0.03 USD", "374.97 USD") if full else ("0.500000", "0.05 USD", "349.95 USD")
    market = "ALPHAUSD.XEUR"
    position = market + "-" + OWNER
    order, trade = "XEUR-1-001", "XEUR-1-002"
    at = "300000000000"
    base = filled + "00 ALPHA"
    reports = {"protection": []}

    def add(stream, identity, **content):
        row = dict(identity=identity, report_sha256=_hash(content))
        if stream != "account":
            row["instrument_id"] = market
        reports[stream] = [row]

    add("account", "XEUR-001", account_id="XEUR-001", account_type="CASH", event_count=2 if full else 3,
        balances=[dict(currency="ALPHA", free=base, locked="0.00000000 ALPHA", total=base),
                  dict(currency="USD", free=cash, locked="0.00 USD", total=cash)],
        commissions=[dict(currency="USD", money=fee)])
    common = dict(client_order_id="O-19700101-000500-001-000-1", venue_order_id=order,
                  position_id=position, instrument_id=market, order_side="BUY")
    add("orders", order, **common, order_type="MARKET", time_in_force="IOC", quantity=size,
        filled_quantity=filled, average_price=float(100).hex(), order_status="FILLED" if full else "CANCELED",
        ts_init_ns=at, ts_last_ns=at, terminal_event_type=None if full else "OrderCanceled", terminal_reason=None)
    add("fills", trade, **common, trade_id=trade, last_price="100.00", last_quantity=filled,
        liquidity_side="TAKER", commission=fee, ts_event_ns=at)
    add("positions", position, position_id=position, instrument_id=market, quantity=filled,
        average_open_price=float(100).hex(), average_close_price=None, realized_pnl="-" + fee,
        side="LONG", ts_opened_ns=at, ts_closed_ns=None)
    return dict(source="independent_account", complete=True, account_uid="XEUR-001", account_mode="NETTING",
                generation=generations[size, quoted], selected_instruments=[market], reports=reports)


def _capture(size, instrument, inputs):
    inventory = _spot_inventory(size, len(inputs) == 2)
    if native.SyntheticOrderActor is not SyntheticOrderActor:
        raise ValueError("unqualified synthetic actor factory")
    bar_type = inputs[-1].data.bar_type
    actor = native.SyntheticOrderActor(bar_type, instrument.id, size)
    if (
        type(actor) is not SyntheticOrderActor
        or type(actor.quantity) is not str or actor.quantity != size
        or type(actor.bar_type) is not type(bar_type) or actor.bar_type != bar_type
        or type(actor.target_instrument_id) is not type(instrument.id)
        or actor.target_instrument_id != instrument.id
    ):
        raise ValueError("synthetic actor inputs changed")
    _, bypass, result = native._run(actor, (instrument,), inputs)
    if bypass or str(actor.id) != OWNER:
        raise ValueError("unqualified native actor or risk engine")
    executions = tuple(
        from_native_event(event, strategy_id=OWNER, order=actor.order)
        for event in actor.order.events if isinstance(event, (OrderFilled, OrderDenied))
    )
    return CapturedRun(
        **{f.name: getattr(result, f.name) for f in fields(result)}, executions=executions,
        spot_inventory=inventory, cached_instruments=tuple(sorted(str(key) for key in actor.cache.instrument_ids())),
    )


@dataclass(frozen=True)
class Evidence:
    generation: str
    watermark: str
    position: dict
    trade: SpotTradeEvent
    # Mutable scratch projection for replay tests; never an export input.
    inventory: ledger.SpotProjection = dataclass_field(compare=False)
    fee: ledger.JournalEvent
    attribution: ledger.JournalEvent
    quantity: Decimal
    pool_cost: Decimal
    owner_amount: Decimal
    rounding: Decimal
    events: tuple
    balances: dict
    capture: CapturedRun


def _check_capture_boundary(result, summary, order, account, full):
    """Only the fixed one-bar and quote-then-bar IOC profiles are replayable."""
    timestamp = str(_END)
    bar_only = ((timestamp, "1", "ALPHAUSD.XEUR", "0"),)
    after_quote = (timestamp, "1", "ALPHAUSD.XEUR", "1")
    quote = (timestamp, "0", "ALPHAUSD.XEUR", "0")
    keys = result.input_order_keys
    if (
        set(summary) != {
            "schema_version", "simulation_requirements", "native_account_configuration",
            "input_total_order_keys", "actor_projection", "strategy_local_accounting",
            "orders", "fills", "positions", "native_accounting",
        }
        or summary["schema_version"] != "nt-v4-simulation-summary/v1"
        or keys not in (bar_only, (quote, after_quote))
        or summary["input_total_order_keys"] != [list(key) for key in keys]
        or not isinstance(result.actor_projection, Mapping)
        or summary["actor_projection"] != result.actor_projection
        or summary["actor_projection"] != {
            "status_after_submit": "SUBMITTED", "status_before_next_input": None,
        }
        or summary["strategy_local_accounting"] != {}
        or not isinstance(result.strategy_local_accounting, Mapping)
        or summary["strategy_local_accounting"] != result.strategy_local_accounting
        or order.get("ts_init_ns") != timestamp or order["ts_last_ns"] != timestamp
        or type(account.get("event_count")) is not int
        or account["event_count"] != (2 if full else 3)
    ):
        raise ValueError("inconsistent synthetic capture boundary")


def replay(result, *, fx=FX):
    if len(result.fills) != 1:
        raise ValueError("single-order fixture requires one fill")
    if type(result.summary_bytes) is not bytes or sha256(result.summary_bytes).hexdigest() != result.summary_sha256:
        raise ValueError("inconsistent synthetic capture boundary: summary digest")
    summary = load_json_strict(result.summary_bytes)
    requirements = native._simulation_requirements(native._data_requirements()).to_dict()
    # Native multi-currency cash has no single base currency; USD is the
    # fixture's funding currency. Compare canonical bytes to distinguish 0/False.
    config = {
        "account_type": "CASH", "allow_cash_borrowing": False, "base_currency": None,
        "default_leverage": "1", "frozen_account": False, "market_type": "spot",
        "oms_type": "NETTING", "starting_balance": "400.00 USD",
        "starting_balance_currency": "USD",
    }
    if (
        canonical_json_bytes(summary.get("simulation_requirements")) != canonical_json_bytes(requirements)
        or canonical_json_bytes(summary.get("native_account_configuration")) != canonical_json_bytes(config)
    ):
        raise ValueError("native configuration mismatch")
    for key in ("orders", "fills", "positions", "native_accounting"):
        if summary[key] != list(getattr(result, key)):
            raise ValueError("detached native projection")
    order, = result.orders
    position, = result.positions
    fill, = result.fills
    account, = result.native_accounting
    if not (
        all(order[k] == fill[k] for k in (
            "venue_order_id", "position_id", "instrument_id", "client_order_id", "order_side",
        ))
        and fill["position_id"] == position["position_id"] == "ALPHAUSD.XEUR-" + OWNER
        and fill["instrument_id"] == position["instrument_id"] == "ALPHAUSD.XEUR"
        and fill["order_side"] == "BUY" and position["side"] == "LONG"
        and fill["ts_event_ns"] == position["ts_opened_ns"] == order["ts_last_ns"]
        and position["quantity"] == fill["last_quantity"] == order["filled_quantity"]
        and fill["liquidity_side"] == "TAKER" and fill["trade_id"]
        and order["order_status"] in ("FILLED", "CANCELED")
    ):
        raise ValueError("ambiguous native ownership")
    if len(result.executions) != 1:
        raise ValueError("expected one execution")
    record, = result.executions
    # The spot OrderFilled carries no position side. Inferring LONG from
    # the resulting position would change this same event's recovery key.
    if record.position_side is not None:
        raise ValueError("unexpected execution position side")
    full = order["order_status"] == "FILLED"
    kind = "ORDER_FILLED" if full else "ORDER_PARTIALLY_FILLED"
    # One deterministic fixture: fixed bar liquidity, no prior holdings,
    # one taker execution. Native averages are encoded as float.hex().
    if not (
        record.event_type == kind and record.account_id == account.get("account_id") == "XEUR-001"
        and account.get("account_type") == "CASH"
        and all(isinstance(fill.get(k), str) and fill[k].strip() == fill[k] != ""
                for k in ("client_order_id", "venue_order_id", "trade_id"))
        # This fixed IOC is untagged. Even extra fields change the fingerprint
        # used by recovery and can contradict the observed protection state.
        and record.payload == {
            "event_class": "OrderFilled",
            "event_state": kind.removeprefix("ORDER_"),
            "leaves_qty": "0.000000" if full else "0.500000",
            "native_strategy_id": OWNER,
            "venue_trade_id": fill["trade_id"],
            "last_qty": fill["last_quantity"],
            "last_px": fill["last_price"],
        }
        and order.get("quantity") == ("0.250000" if full else "1.000000")
        and fill["last_quantity"] == ("0.250000" if full else "0.500000")
        and order.get("time_in_force") == "IOC" and order.get("order_type") == "MARKET"
        and order["terminal_event_type"] == (None if full else "OrderCanceled")
        and order["terminal_reason"] is None
        and position["ts_closed_ns"] is None and position["average_close_price"] is None
        and order.get("average_price") == position.get("average_open_price") == (100.0).hex()
        and fill["last_price"] == "100.00"
        and record.attribution_state == "OWNED" and record.strategy_id == OWNER
        and not record.reconciliation
        and record.client_order_id == fill["client_order_id"]
        and record.venue_order_id == fill["venue_order_id"]
        and record.position_id == fill["position_id"]
        and record.instrument_id == fill["instrument_id"]
        and str(record.ts_event_ns) == fill["ts_event_ns"]
        and record.ts_init_ns == _END and record.protection_state == "NONE"
    ):
        raise ValueError("execution record mismatch")
    if fx != FX:
        raise ValueError("fixture requires explicit trade valuation")
    qty, price = Decimal(fill["last_quantity"]), Decimal(fill["last_price"])
    _check_capture_boundary(result, summary, order, account, full)
    # Native fixture observations, not a fee calculation or a venue rule.
    if fill["commission"] != ("0.03 USD" if full else "0.05 USD"):
        raise ValueError("fee evidence mismatch: synthetic IOC profile")
    fee_text, asset = fill["commission"].split()
    at = int(fill["ts_event_ns"]) // 1_000_000
    if asset != "USD" or account["commissions"] != [{"currency": asset, "money": fill["commission"]}]:
        raise ValueError("fee evidence mismatch")
    if position.get("realized_pnl") != "-" + fill["commission"]:
        raise ValueError("execution record mismatch: realized commission")
    trade = SpotTradeEvent(
        source="synthetic", account_namespace="PF11", symbol="ALPHAUSD",
        base_asset="ALPHA", quote_asset="USD", trade_id=fill["trade_id"],
        order_id=fill["venue_order_id"], venue_identity="synthetic:ALPHAUSD:" + fill["trade_id"],
        event_time_ms=at, fetched_at_ms=at, is_buyer=True, is_maker=False,
        quantity=qty, quote_quantity=qty * price, price=price,
        commission=Decimal(fee_text), commission_asset=asset, raw_payload_hash=_hash(dict(fill)),
        quote_usdt_value=qty * price * fx, quote_valuation_time_ms=at,
        quote_valuation_hash=_hash(["USD/USDT", str(fx), at]),
    )
    inventory = ledger.SpotProjection(
        opening_assets={"USD": Decimal(400)}, opening_costs={"USD": Decimal(400) * fx},
    )
    inventory.apply_trade(trade)
    expected = {"ALPHA": inventory.asset_quantity("ALPHA"), "USD": inventory.asset_quantity("USD")}
    observed = {}
    for row in account["balances"]:
        currency = row["currency"]
        if currency in observed or currency not in expected:
            raise ValueError("native balances do not reconcile: ambiguous currency")
        precision = 2 if currency == "USD" else 8
        total = f"{expected[currency]:.{precision}f} {currency}"
        zero = f"{0:.{precision}f} {currency}"
        if row["total"] != total or row["free"] != total or row["locked"] != zero:
            raise ValueError("native balances do not reconcile: inconsistent native money")
        observed[currency] = Decimal(row["total"].split()[0])
    if observed != expected or inventory.unresolved_identities:
        raise ValueError("native balances do not reconcile")
    events = ledger.spot_trade_journal_events(
        trade, quote_disposal_pnl=inventory.quote_disposal_by_identity[trade.venue_identity],
    )
    if tuple(e.idempotency_key for e in events) != ledger.spot_source_expected_journal_keys(trade):
        raise ValueError("incomplete journal")
    fee, = (e for e in events if e.event_type == "COMMISSION" and e.asset == "USDT")
    ownership = attribution.attribute_spot_economic_event(fee, strategy_id=OWNER)
    journal = (*events, ownership)
    rebuilt = ledger.rebuild_projection(journal)
    return Evidence(
        result.summary_sha256, _hash([e.content_hash for e in journal]), dict(position),
        trade, inventory, fee, ownership, expected["ALPHA"], inventory.cost_basis("ALPHA"),
        rebuilt.balance("STRATEGY", OWNER, "COMMISSION", "USDT", "USDT"),
        rebuilt.balance("HOUSE", ledger.HOUSE_ROUNDING, "ROUNDING", "USDT", "USDT"),
        events, rebuilt.balances, result,
    )


def _same_cut(actual, expected):
    # Decimal zeros, booleans and floats can compare equal in Python.
    if type(actual) is not type(expected):
        return False
    if is_dataclass(expected):
        return all(
            _same_cut(getattr(actual, item.name), getattr(expected, item.name))
            for item in fields(expected) if item.compare
        )
    if isinstance(expected, dict):
        if all(type(key) is str for key in expected) and any(type(key) is not str for key in actual):
            return False
        return actual.keys() == expected.keys() and all(
            _same_cut(actual[key], value) for key, value in expected.items()
        )
    if isinstance(expected, (tuple, list)):
        return len(actual) == len(expected) and all(
            _same_cut(a, b) for a, b in zip(actual, expected)
        )
    return actual == expected


def project(journal, *, mark_age=0, conversion=True, mark_price=Decimal("101")):
    # Rebuild from the captured native observations, not a caller-supplied
    # watermark. Only the fresh replay may supply calculator inputs.
    checked = replay(journal.capture)
    if not _same_cut(journal, checked):
        raise ValueError("inconsistent synthetic journal cut")
    journal = checked
    trade = journal.trade
    at = trade.event_time_ms
    generation = journal.generation

    def mark(asset, quote, price):
        return pnl.ValuationEvidence(
            asset, quote, price, at, at, "synthetic:" + asset,
            _hash([asset, quote, str(price), at]), generation,
        )

    position = journal.position
    fee = journal.fee
    # Aggregate the source economic root once. Reclassification preserves
    # pool value; do not treat the house residual as strategy economics.
    output = pnl.calculate(pnl.CalculatorInput(
        as_of_ms=at + mark_age, source_generation=generation,
        journal_watermark=journal.watermark,
        journal_facts=(pnl.JournalFact(
            fee.idempotency_key, fee.source_identity, "PF11-account", "COMMISSION",
            fee.amount, fee.asset, at, fee.source_payload_hash, generation,
        ),),
        positions=(pnl.PositionMark(
            position["position_id"], "PF11-account", position["instrument_id"],
            "ALPHA", position["side"], journal.quantity, trade.price, mark_price,
            "USD", mark("ALPHA", "USD", mark_price),
            mark("USD", "USDT", FX) if conversion else None,
        ),),
    ))
    payload = pnl.projection_to_api(output)
    return build_projection_envelope(
        resource="synthetic_account_pnl", method=output.calculator_id,
        method_version=output.calculator_version, as_of_ms=output.as_of_ms,
        source={**payload["source"], "kind": "synthetic"},
        payload=payload, state="fresh", reason=None,
    )


def marked_wallet(run, rows, *, mark_price):
    """One synthetic no-flow interval, not a portfolio or trading admission."""
    from nui.sdk.api_contract import projection_to_export_rows

    if type(mark_price) is not Decimal or str(mark_price) not in ("100", "101"):
        raise ValueError("marked wallet requires a fixed synthetic price")
    journal = replay(run)
    expected = projection_to_export_rows(project(journal, mark_price=mark_price))
    if type(rows) is not list or canonical_json_bytes(rows) != canonical_json_bytes(expected):
        raise ValueError("marked wallet export mismatch")
    net, = (row for row in expected if row["metric"] == "net_pnl")
    account, = run.native_accounting
    at = journal.trade.event_time_ms
    # replay checked both native currencies, opening cash and zero locks.
    wallet = {r["currency"]: Decimal(r["total"].split()[0]) for r in account["balances"]}
    equity = (wallet["USD"] + wallet["ALPHA"] * mark_price) * FX
    opening = Decimal(400) * FX
    if not (
        net["metric_state"] == "KNOWN" and net["as_of_ms"] == at
        and net["source_generation"] == journal.generation
        and net["journal_watermark"] == journal.watermark
        and type(net["value"]) is str and Decimal(net["value"]) == equity - opening
    ):
        raise ValueError("marked wallet balance mismatch")
    epoch = pnl.PerformanceEpoch(
        account["account_id"], "synthetic:1", journal.generation, journal.watermark, at - 1, opening,
    )
    cut = pnl.EquityCut(epoch, "post-fill", at, at, "MARK", equity, Decimal(0), equity)
    return pnl.segmented_performance(
        epoch=epoch, as_of_ms=at, expected_ids=("post-fill",), cuts=(cut,), complete=True,
    )


def restore_inventory(run, *, rebuilt, stop, uncertain_commands):
    """A separate synthetic checkpoint, never inferred from interrupted recovery."""
    journal = replay(run)
    account, = run.native_accounting
    trade = journal.trade
    at = trade.event_time_ms
    uid = account["account_id"]
    if type(uncertain_commands) is not list or not all(
        type(item) is str and item.strip() for item in uncertain_commands
    ):
        raise ValueError("explicit command inventory required")
    balances = [
        [*key, ledger._decimal_text(amount)]
        for key, amount in sorted(journal.balances.items())
    ]

    def row(group, identity, digest):
        return {"id": _hash([uid, group, identity]), "sha256": digest, "at_ms": at}

    # One terminal order is already in the backup. Its fill, fee and
    # resulting balances arrive in the same millisecond after the checkpoint.
    rows = {
        "orders": [row("orders", trade.order_id, _hash(dict(run.orders[0])))],
        "fills": [row("fills", trade.venue_identity, trade.raw_payload_hash)],
        "fees": [row("fees", trade.venue_identity, _hash([
            journal.fee.content_hash, journal.attribution.content_hash,
        ]))],
        "assets": [row("assets", trade.venue_identity, _hash([journal.watermark, balances]))],
        "wallets": [
            row("wallets", [trade.venue_identity, item["currency"]], _hash(dict(item)))
            for item in account["balances"]
        ],
        "cashflows": [], "funding": [],
    }
    before = {key: [] for key in rows}
    before["orders"] = [dict(rows["orders"][0])]
    scope = {key: _hash(["PF11-checkpoint", key]) for key in (
        "attempt", "manifest", "schema", "quiescence", "active", "target", "pre_restore_snapshot",
    )}
    scope.update(
        source=run.summary_sha256, account=_hash([uid, "NETTING"]),
        epoch=_hash([uid, OWNER, "synthetic:1"]), backup=_hash(before),
    )
    return {
        "scope": scope, "backup_ms": at, "through_ms": at + 1,
        "stops": {_hash([uid, OWNER]): stop}, "uncertain_commands": uncertain_commands.copy(),
        **({"rows": rows} if rebuilt else {"before": before, "delta": rows}),
    }


def restart_pages(run):
    """One capture, one page per stream. The actor never issues a protective order."""
    journal = replay(run)
    def report(row, key):
        item = dict(identity=row[key], report_sha256=_hash(dict(row)))
        if "instrument_id" in row:
            item["instrument_id"] = row["instrument_id"]
        return item

    records = {
        "account": [report(run.native_accounting[0], "account_id")],
        "orders": [report(run.orders[0], "venue_order_id")],
        "fills": [report(run.fills[0], "trade_id")],
        "positions": [report(run.positions[0], "position_id")],
        "protection": [],
    }
    return [
        {
            "stream": stream, "page_index": 0, "page_count": 1,
            "generation": run.summary_sha256, "watermark": stream + ":" + journal.watermark,
            "account_uid": run.executions[0].account_id, "account_mode": "NETTING",
            "authority": "nautilus_trader",
            "records": rows,
        }
        for stream, rows in records.items()
    ]


def assess_restart(run, pages, *, pending=False):
    from tests.v4.platform.test_restart_state import commands, reconciler

    expected = restart_pages(run)
    uncertain = ["pending-command"] if pending else []
    if canonical_json_bytes(pages) != canonical_json_bytes(expected):
        uncertain.append("capture-mismatch")
    # Rebuild the fixed script, not its reports from the observed capture.
    # Even an internally consistent replacement must match this IOC profile.
    script = _spot_inventory(run.orders[0]["quantity"], len(run.input_order_keys) == 2)
    inventory = {}  # Missing evidence must never select PF6.1 page-only mode.
    if script and _same_cut(run.spot_inventory, script) and type(run.cached_instruments) is tuple:
        inventory = {**script, "cached_instruments": list(run.cached_instruments)}
    check = reconciler.evaluate_reconciliation_completeness(
        account_inventory=inventory,
        account_uid=run.executions[0].account_id, account_mode="NETTING",
        generation=run.summary_sha256, pages=pages, uncertain_items=uncertain,
        retry_counts={page["stream"]: 0 for page in expected},
    )
    # Keep observed exposure from the native run even if a page is lost.
    order, = run.orders
    phase = "filled" if order["order_status"] == "FILLED" else "cancelled"
    state = reconciler.build_native_state_evidence(
        order_phase=phase, generation=run.summary_sha256,
        reconciliation_complete=check["complete"],
        native_orders=[{
            "native_id": order["venue_order_id"], "status": order["order_status"], "phase": phase,
        }],
        native_positions=[{"native_id": run.positions[0]["position_id"], "status": "OPEN"}],
        native_protection=[],
        pending_commands=[{"native_id": "pending-command", "status": "UNCERTAIN"}] if pending else [],
    )
    coverage = reconciler.evaluate_native_protection_coverage(
        native_positions=state["positions"], native_protection=state["protection"],
        reconciliation_complete=state["complete"], generation=state["generation"],
    )
    decision = commands.evaluate_native_restart_control(
        "restart", observed_state="stopped", desired_state="RUNNING", native_state=state,
        operator_stop=False, risk_stop=False, supervisor_owned=True,
    )
    return check, coverage, decision


def lifecycle_observation(run, pages, *, pending: bool):
    """One synthetic RECONCILE observation, never a process or trading command."""
    from nui.sdk.api_contract import build_command_receipt
    from tests.v4.platform.test_restart_state import commands

    if type(pending) is not bool:
        raise ValueError("explicit pending command observation required")
    record, = run.executions
    # The fingerprint includes the native event UUID and account. Neither
    # the received pages nor their eventual verdict identifies the intent.
    intent = ["RECONCILE", run.summary_sha256, record.fingerprint]
    command_id = _hash(["command_id", *intent])
    history = [dict(command_id=command_id, lifecycle_state="queued", version=0)]

    def advance(target, **kwargs):
        row = history[-1]
        history.append(commands.transition_lifecycle(
            row, target, expected_version=row["version"], claimant="synthetic-observer", **kwargs,
        ))

    advance("claimed")
    advance("dispatched")
    check, _, restart = assess_restart(run, pages, pending=pending)
    # assess_restart compares all five streams to the native capture.
    # A missing or conflicting inventory is unknown, never evidence of flat.
    rows = check["records_by_stream"] if check["complete"] else None
    evidence = commands.evaluate_lifecycle_control(
        "reconcile", observed_state="stopped", reconciliation_complete=check["complete"],
        generation=check["generation"] if rows is not None else None,
        expected_generation=run.summary_sha256, uncertain_commands=int(pending),
        # replay() requires the only IOC to be terminal (filled or canceled).
        open_orders=None if rows is None else [],
        open_positions=None if rows is None else [r["identity"] for r in rows["positions"]],
        protection=None if rows is None else [r["identity"] for r in rows["protection"]],
    )
    evidence["command_id"] = command_id
    if evidence["outcome"] == "verified":
        advance("verified", verification_evidence=evidence, expected_generation=run.summary_sha256)
    else:
        advance("uncertain")
    state = history[-1]["lifecycle_state"]
    receipt = build_command_receipt(
        command_id=command_id, correlation_id=record.native_event_id,
        idempotency_key=_hash(["idempotency_key", *intent]), command="RECONCILE",
        state=state, outcome_type=state.upper(), outcome_known=state == "verified",
        as_of_ms=record.ts_event_ns // 1_000_000,
        reason=None if state == "verified" else check["reason"],
    )
    return history, evidence, receipt, restart


def interrupted_recovery(run, pages):
    """Observe a process restart after the native fill, never a new dispatch."""
    from nui.sdk.api_contract import build_recovery_receipt

    check, coverage, decision = assess_restart(run, pages)
    record, = run.executions
    operation = record.client_order_id
    context = {
        "schema_version": "nt-v4-pf6-recovery-replay/v1",
        "account_uid": record.account_id, "account_mode": check["account_mode"],
        "strategy_id": OWNER, "owner_id": "synthetic-node",
        "config_identity": run.summary_sha256, "source_identity": native.ADAPTER_ID,
        "accounting_epoch": "synthetic:1", "desired_state": "STOPPED",
    }
    observed = [
        {"type": "FILL", "fill_state": "FULL" if record.event_type == "ORDER_FILLED" else "PARTIAL"},
        {"type": "PROCESS_RESTART"},
        {
            "type": "RECONCILIATION", "complete": check["complete"], "owner_state": "KNOWN",
            "command_state": run.orders[0]["order_status"] if check["complete"] else "UNKNOWN",
            "protection_state": "ABSENT" if coverage["missing_position_ids"] else "UNKNOWN",
        },
    ]
    context["events"] = [
        dict(row, operation_id=operation, sequence=i, event_id=f"{record.native_event_id}:{i}")
        for i, row in enumerate(observed, 1)
    ]
    replayed = evaluate_recovery_replay(context)
    if decision["entry_ready"] or replayed["converged"] or not replayed["uncertain"]:
        raise ValueError("unprotected capture cannot verify recovery")
    # Reuse the synthetic PF6.2 observation profile. Its durable row, CAS and
    # lease are scenario inputs, not real storage or permission to recover.
    path = Path(__file__).resolve().parents[2] / "fixtures/recovery_cases.json"
    episode = load_json_strict(path.read_bytes())["base_episode"]
    identity = {name: context[name] for name in episode["policy"]["identity"]}
    binding = {"episode_id": run.summary_sha256, "operation_id": operation}
    episode.update(identity, **binding)
    for name in ("intent", "durable", "restart", "idempotency", "risk", "postconditions"):
        episode[name].update(binding)
    episode["lease"]["operation_id"] = operation
    episode["intent"]["id"] = record.native_event_id
    episode["policy"].update(identity=identity, scope="account:" + record.account_id)
    episode["postconditions"].update(required=["fresh_reconciliation"], satisfied=check["complete"])
    # Later reconciliation changes the observations, not the interruption.
    key = _hash(["idempotency_key", "INTERRUPTED_RECOVERY", run.summary_sha256, record.fingerprint])
    episode["idempotency"]["key"] = key
    episode["outcome"] = {"type": "UNCERTAIN", "known": False}
    result = evaluate_recovery_episode(episode)
    expected = {"uncertain_outcome"}
    if not check["complete"]:
        expected.add("postconditions_incomplete")
    if (
        result["outcome"] != "uncertain" or set(result["reasons"]) != expected
        or result["observe_only"] is not True
        or any(result[name] is not False for name in (
            "dispatch_allowed", "venue_mutation", "restart_safe", "terminal",
        ))
    ):
        raise ValueError("unsafe interrupted recovery episode")
    receipt = build_recovery_receipt(
        **binding, correlation_id=record.native_event_id, idempotency_key=key,
        outcome_type=result["outcome"].upper(), outcome_known=False, verification_state="unknown",
        as_of_ms=record.ts_event_ns // 1_000_000, reason=replayed["outcome"],
    )
    return replayed, receipt


def incident_alert(run):
    """Synthetic channel evidence for this specific unprotected native fill."""
    event, = run.executions
    identity = _hash(["UNPROTECTED", run.summary_sha256, event.fingerprint, event.position_id])
    now = event.ts_event_ns // 1_000_000
    return {
        "alert_id": identity, "raised_at_ms": now, "as_of_ms": now + 2,
        "severity": "critical", "delivery_required": True, "handler_auto_remediation": False,
        "delivery_attempts": [
            {"channel": "synthetic", "result": "delivered", "receipt_id": _hash(["attempt", identity])},
        ],
        "acknowledgement": {"status": "acknowledged", "deadline_ms": now + 1},
        "escalation": [{"recipient": "synthetic-secondary", "result": "delivered"}],
    }


def incident_hold(run, pages, alert, *, pending, risk_stop):
    """Observe a simulated reducing supervisor; never dispatch a restart."""
    from nui.sdk.operational_controls_contract import build_alert_receipt
    from nui.sdk.supervisor_onboarding_contract import evaluate_supervisor_lifecycle

    if type(risk_stop) is not bool:
        raise ValueError("explicit risk-stop observation required")
    _, evidence, _, restart = lifecycle_observation(run, pages, pending=pending)
    if restart["entry_ready"] or restart["outcome"] not in {"failed", "blocked"}:
        raise ValueError("unprotected position cannot restart")

    expected = incident_alert(run)
    delivery = build_alert_receipt(alert)
    if any(delivery[key] != expected[key] for key in ("alert_id", "raised_at_ms", "severity")):
        raise ValueError("alert does not identify this incident")
    # This scenario has a single simulated attempt and a fixed escalation
    # route. Missing attempts remain explicit PF7 delivery denials.
    attempts = delivery["delivery_attempts"]
    if (
        len(attempts) > 1
        or any(row[key] != expected["delivery_attempts"][0][key]
               for row in attempts for key in ("channel", "receipt_id"))
        or len(delivery["escalation"]) > 1
        or any(row["recipient"] != expected["escalation"][0]["recipient"]
               for row in delivery["escalation"])
    ):
        raise ValueError("delivery route does not match the simulated incident")

    # The synthetic actor holds an open leg and never issued protection.
    # Model a subsequent REDUCING observation, not a claim of persistence
    # or dispatch inferred from the preceding desired-state decision.
    supervisor = evaluate_supervisor_lifecycle(
        "restart", observed_state="REDUCING", supervisor_owned=True,
        command_id=_hash(["RESTART", evidence["command_id"]]), persistence_succeeded=True,
        operator_stop=False, risk_stop=risk_stop, uncertain_commands=evidence["uncertain_commands"],
        reconciliation_complete=evidence["complete"], native_state_known=evidence["complete"],
        gates_current=False,
    )
    return evidence, restart, supervisor, delivery

def _minute_actor():
    """PF0.4 actor file plus embedded constructor inputs, never a live strategy."""
    from ntv4.runtime.native_host import NativeSourceIdentity

    module = "tests.v4.platform.fixtures.synthetic_order_actor"
    identity = NativeSourceIdentity(
        strategy_id=OWNER, strategy_version="PF0.4",
        strategy_path="tests/v4/platform/fixtures/synthetic_order_actor.py",
        strategy_import_path=module + ":SyntheticOrderActor",
        config_id="synthetic-minute-ioc", config_path="synthetic/actor-inputs.json",
        config_import_path=module + ":_SyntheticOrderConfig",
        config_sha256="169c45aea02e8109c4c302cc5f8b4c506a1c681301492a5f72b942714d790e4a",
        source_commit="c76b8ee9931450574050b82043e22896a9a0a8de",
        source_tree="1e1c0b18d32b2bf61d70430c3ef83ba983d1fcbc",
        source_sha256="29d31e802f439ed26b3db1c9f997c650565c1e3edf7051177e92dd3550b5d5db",
    )
    # Only the fixed sibling file is read. The config key names an
    # in-memory document, not an installed file or a strategy import.
    materials = {
        identity.strategy_path: Path(__file__).with_name("synthetic_order_actor.py").read_bytes(),
        identity.config_path: canonical_json_bytes(dict(
            bar_type="ALPHAUSD.XEUR-5-MINUTE-LAST-EXTERNAL",
            target_instrument_id="ALPHAUSD.XEUR", quantity="0.250000",
        )),
    }
    return identity, materials


def minute_case():
    """Synthetic PF8/PF2.2 evidence for a single fixed ALPHAUSD interval."""
    from nautilus_trader.model.data import BarType
    from nautilus_trader.model.objects import Price, Quantity
    from tests.v4.platform.test_onboarding import _minute_data

    command = _minute_data()
    identity, materials = _minute_actor()
    command["manifest"].update(
        strategy_id=identity.strategy_id, strategy_version=identity.strategy_version,
        executable_path=identity.strategy_path, config_path=identity.config_path,
        source_commit=identity.source_commit, config_id=identity.config_id,
        config_sha256=identity.config_sha256,
    )
    data = command["manifest"]["data"]
    instrument = str(native.synthetic_instrument().id)
    data.update(instrument=instrument, warmup_bars=5)
    manifest_pin = command["evidence"]["manifest_sha256"] = _hash(command["manifest"])
    bar_type = BarType.from_str(instrument + "-" + data["bar_type"])
    minute = _END // 5
    bars = tuple(
        Bar(bar_type, Price.from_str("95.00"), Price.from_str("110.00"),
            Price.from_str("90.00"), Price.from_str("100.00"),
            Quantity.from_str("0.400000"), close, close)
        for close in range(minute, _END + 1, minute)
    )
    catalog = _hash([Bar.to_dict(bar) for bar in bars])
    request, observed = command["request"], command["observation"]
    subscription = instrument + ":" + data["bar_type"]
    for record in (request, observed):
        record.update(data_requirements_id="pf8:" + manifest_pin, instrument_set_id=instrument,
                      source_binding_id=identity.source_commit)
        record["streams"][0]["warmup_observations"] = len(bars)
    request.update(subscription_ids=[subscription], window_end_exclusive_ns=_END,
                   retention_end_ns=_END, expected_catalog_sha256=catalog,
                   expected_metadata_sha256=_METADATA)
    observed.update(catalog_sha256=catalog, metadata_sha256=_METADATA)
    observed["subscriptions"][0]["subscription_id"] = subscription
    observed["streams"][0].update(observed_open_ns=list(range(0, _END, minute)),
                                  settled_through_ns=_END, retained_through_ns=_END,
                                  cursor_next_open_ns=_END)
    # Independent fixed PF2.2 pins: recomputing both from a drifted
    # fixture would silently bless a different source or observation.
    command.update(
        expected_request_sha256="14e8f44f47c75bf69b42e9240c9a1fc4f989c504273f790bd0837a9f9cc1bd8e",
        expected_evidence_sha256="ca0a8b701039b800a009acad7fd7ab2ee4c0f85cfd87b77742adf623028d0693",
        identity=identity, materials=materials,
        expected_identity_sha256="8bb9457e1838bd9fa38cb0ef169a769212fc8a38a55aa5522ab0d089e9a2c6d0",
    )
    return bars, command


def execute_minutes(bars, command):
    """Validate the exact five-minute source cut before native aggregation."""
    from nui.sdk.supervisor_onboarding_contract import evaluate_source_bound_onboarding_command

    expected, reference = minute_case()
    if type(bars) is not tuple or len(bars) != len(expected) or not _same_cut(command, reference):
        raise ValueError("minute observation mismatch")
    for bar, original in zip(bars, expected, strict=True):
        if type(bar) is not Bar or bar.is_revision or Bar.to_dict(bar) != Bar.to_dict(original):
            raise ValueError("minute identity mismatch")
        _check_fixed_point(bar, Bar.to_dict(original), ("open", "high", "low", "close", "volume"))

    onboarding = evaluate_source_bound_onboarding_command("validate", **reference)
    if onboarding["outcome"] != "ALLOW" or onboarding["entry_admission"] != "DENY":
        raise ValueError("minute validation denied")
    (quote, target), evidence = feed_case()
    config = load_json_strict(reference["materials"][reference["identity"].config_path])
    if (str(target.data.bar_type) != config["bar_type"]
            or str(target.data.bar_type.instrument_id) != config["target_instrument_id"]):
        raise ValueError("minute actor configuration mismatch")
    builder = BarBuilder(native.synthetic_instrument(), target.data.bar_type)
    for bar in bars:
        builder.update_bar(bar, bar.volume, bar.ts_init)
    aggregate = builder.build(_END, _END)
    inputs = (quote, native.SimulationInput(target.stream_id, target.instrument_id,
                                            target.source_sequence, aggregate))
    receipt, run = execute_ready(config["quantity"], inputs, evidence)
    return onboarding, receipt, run


def proposal_order(*, client="new", instrument="BTCUSDT-PERP.BINANCE", quantity="1", price="942", **changes):
    """Build only the unsubmitted order used by the synthetic PF5.3 profile."""
    from nautilus_trader.core.uuid import UUID4
    from nautilus_trader.model.enums import OrderSide
    from nautilus_trader.model.identifiers import ClientOrderId, InstrumentId, StrategyId, TraderId
    from nautilus_trader.model.objects import Price, Quantity
    from nautilus_trader.model.orders import LimitOrder

    options = dict(
        trader_id=TraderId("NTV4-S1-V1C-001"), strategy_id=StrategyId("S1_V1C-001"),
        instrument_id=InstrumentId.from_str(instrument), client_order_id=ClientOrderId(client),
        order_side=OrderSide.BUY, quantity=Quantity.from_str(quantity), price=Price.from_str(price),
        init_id=UUID4(), ts_init=19_000_000,
    )
    return LimitOrder(**{**options, **changes})


def native_proposal(order) -> pnl.PendingIncrease:
    """Observe one initialized BUY in the fixed PF5.3 fixture, never a live intent."""
    from nautilus_trader.core.uuid import UUID4
    from nautilus_trader.model.enums import OrderStatus
    from nautilus_trader.model.events import OrderInitialized
    from nautilus_trader.model.identifiers import ClientOrderId, InstrumentId, StrategyId, TraderId
    from nautilus_trader.model.objects import Price, Quantity
    from nautilus_trader.model.orders import LimitOrder

    if type(order) is not LimitOrder or order.status != OrderStatus.INITIALIZED or order.event_count != 1:
        raise ValueError("expected initialized native proposal")
    # Reconstruct the only supported profile, independent of the pending rows.
    # Check both the current order and its initialization event: quote quantity
    # can be changed locally without appending another event.
    event = order.init_event
    if type(event) is not OrderInitialized:
        raise ValueError("unsupported native proposal event")
    for current, initial, kind in (
        (order.client_order_id, event.client_order_id, ClientOrderId),
        (order.trader_id, event.trader_id, TraderId),
        (order.strategy_id, event.strategy_id, StrategyId),
        (order.instrument_id, event.instrument_id, InstrumentId),
        (order.init_id, event.id, UUID4),
    ):
        if type(current) is not kind or type(initial) is not kind or current != initial:
            raise ValueError("inconsistent native proposal identity")
    options = event.options
    if not (
        type(options) is dict and all(type(key) is str for key in options)
        and set(options) == {"price", "display_qty", "expire_time_ns"}
        and type(options["price"]) is str and options["display_qty"] is None
        and type(options["expire_time_ns"]) is int
        and event.tags is None and event.exec_algorithm_params is None
    ):
        raise ValueError("malformed native proposal options")
    # Native from_raw may carry finer units than its formatted text.
    for value, kind in (
        (order.quantity, Quantity), (order.leaves_qty, Quantity), (event.quantity, Quantity),
        (order.filled_qty, Quantity), (order.price, Price),
    ):
        if type(value) is not kind:
            raise ValueError("unsupported native proposal number")
        decoded = kind.from_str(str(value))
        if decoded.raw != value.raw or decoded.precision != value.precision:
            raise ValueError("inexact native proposal units")
    client, instrument = order.client_order_id.value, order.instrument_id.value
    quantity, price = str(order.leaves_qty), str(order.price)
    reference = proposal_order(client=client, instrument=instrument, quantity=quantity,
                               price=price, init_id=order.init_id)
    if (
        order.to_dict() != reference.to_dict()
        or event.to_dict(event) != event.to_dict(reference.init_event)
        or order.leaves_qty.precision != order.quantity.precision
        or order.price.as_decimal() <= 0
    ):
        raise ValueError("unsupported native proposal")
    # Native as_decimal() alone discards trailing zeroes. Keep declared precision.
    return pnl.PendingIncrease(
        client, None, instrument, Decimal(quantity), Decimal(price), True,
        order.ts_init // 1_000_000, "generation-1", "row:1",
    )


def proposal_snapshot(order):
    """Separate immutable test oracle for native and event state, including raw units."""
    import json

    from nautilus_trader.model.identifiers import ClientOrderId

    event = order.init_event
    return (
        tuple((type(client), ClientOrderId.value.__get__(client))
              for client in (order.client_order_id, event.client_order_id)),
        json.dumps(order.to_dict()),
        json.dumps(event.to_dict(event)),
        tuple((type(key), type(value)) for key, value in event.options.items()),
        tuple((type(value), value.raw, value.precision) for value in
              (order.price, order.quantity, order.leaves_qty, order.filled_qty, event.quantity)),
        order.event_count,
    )
