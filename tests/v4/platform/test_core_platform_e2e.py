"""PF11.1 isolated native-to-export slice, not host or release qualification."""

from decimal import Decimal

import pytest

from nui.sdk.api_contract import projection_to_export_rows
from tests.v4.platform.fixtures.synthetic_accounting import execute, project, replay


@pytest.mark.parametrize("size,status,filled,fee,net", [
    ("0.250000", "FILLED", "0.25", "-0.0306", "0.2244"),
    ("1.000000", "CANCELED", "0.50", "-0.051", "0.459"),
])
def test_native_fill_to_read_only_export(size, status, filled, fee, net):
    native = execute(size)
    assert native.orders[0]["order_status"] == status
    record, = native.executions
    assert record.event_type == (
        "ORDER_FILLED" if status == "FILLED" else "ORDER_PARTIALLY_FILLED"
    )
    journal = replay(native)
    assert record.payload["venue_trade_id"] == journal.trade.trade_id
    assert record.venue_order_id == journal.trade.order_id
    assert record.position_id == journal.position["position_id"]
    assert journal.quantity == Decimal(filled)
    quantity = Decimal(filled)
    expected = {
        "quote": ("UNATTRIBUTED", "USDT", -quantity * 102),
        "base": ("UNATTRIBUTED", "ALPHA", quantity),
        "quote_native": ("UNATTRIBUTED", "USD", -quantity * 100),
        "quote_disposal": ("REALIZED_PNL", "USDT", Decimal(0)),
        "fee": ("COMMISSION", "USD", Decimal(fee) / Decimal("1.02")),
        "fee_value": ("COMMISSION", "USDT", Decimal(fee)),
    }
    assert len(journal.events) == len(expected)
    for event in journal.events:
        suffix = event.idempotency_key.split(":")[-1]
        assert event.idempotency_key == f"venue:{journal.trade.venue_identity}:{suffix}"
        assert event.source_identity == journal.trade.venue_identity
        assert event.source_payload_hash == journal.trade.raw_payload_hash
        assert event.event_time_ms == journal.trade.event_time_ms
        component, asset, amount = expected.pop(suffix)
        assert (event.event_type, event.asset, event.amount) == (component, asset, amount)
        posting, = event.postings
        key = ("HOUSE", "HOUSE/UNATTRIBUTED", component, "USDT", asset)
        assert (posting.account_scope, posting.account_key, posting.component,
                posting.currency, posting.asset) == key
        assert posting.amount == amount
        assert journal.balances[key] == (0 if suffix == "fee_value" else amount)
    assert not expected
    assert journal.fee.amount == Decimal(fee)
    assert journal.fee.source_payload_hash == journal.trade.raw_payload_hash
    assert journal.attribution.reclassifies_identity == journal.fee.idempotency_key
    assert journal.attribution.amount == 0
    assert journal.owner_amount + journal.rounding == journal.fee.amount
    assert journal.rounding == (Decimal("-0.0006") if status == "FILLED" else 0)
    assert journal.pool_cost == Decimal(filled) * 102 - Decimal(fee)
    envelope = project(journal)
    assert envelope["source"]["kind"] == "synthetic"
    assert envelope["resource"] == "synthetic_account_pnl"
    assert envelope["source"]["read_only"] is True
    assert envelope["payload"]["reporting_currency"] == "USDT"
    exported = projection_to_export_rows(envelope)
    assert len(exported) == len({row["metric"] for row in exported})
    rows = {row["metric"]: row for row in exported}
    assert rows.keys() == envelope["payload"]["metrics"].keys()
    for name, row in rows.items():
        metric = envelope["payload"]["metrics"][name]
        assert row["value"] == metric["value"]
        assert row["metric_state"] == metric["state"]
        assert row["method_version"] == envelope["payload"]["calculator"]["version"]
        assert row["journal_watermark"] == journal.watermark
    assert Decimal(rows["fees"]["value"]) == Decimal(fee)
    assert Decimal(rows["net_pnl"]["value"]) == Decimal(net)
    # The native buy-side fee is already in pool cost; only gross trade
    # basis may feed the calculator when commission is separately journaled.
    assert Decimal(rows["valuation"]["value"]) - journal.pool_cost == Decimal(net)
    assert project(replay(native)) == envelope


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("stop", ["PAUSED", "KILLED"])
def test_restore_inventory_preserves_native_journal(size, stop):
    from hashlib import sha256

    from ntv4.validation.canonical import canonical_json_bytes
    from nui.sdk.restore_delta import compare_restore
    from tests.v4.platform.fixtures.synthetic_accounting import restore_inventory

    original, rebuilt = execute(size), execute(size)
    assert original.executions[0].native_event_id != rebuilt.executions[0].native_event_id
    args = {"stop": stop, "uncertain_commands": []}
    source = restore_inventory(original, rebuilt=False, **args)
    target = restore_inventory(rebuilt, rebuilt=True, **args)
    journal = replay(original)
    boundary = journal.trade.event_time_ms
    assert source["backup_ms"] == boundary
    assert source["before"]["orders"] == source["delta"]["orders"]
    assert source["before"]["orders"][0]["at_ms"] == boundary
    assert source["delta"]["fills"][0]["at_ms"] == boundary
    assert source["delta"]["fills"][0]["sha256"] == journal.trade.raw_payload_hash
    assert source["delta"]["fees"][0]["sha256"] == sha256(
        canonical_json_bytes([journal.fee.content_hash, journal.attribution.content_hash])
    ).hexdigest()
    delta = source["delta"]
    account, = original.native_accounting
    order, = original.orders

    def digest(value):
        return sha256(canonical_json_bytes(value)).hexdigest()

    assert delta["orders"][0]["sha256"] == digest(dict(order))
    assert [row["sha256"] for row in delta["wallets"]] == [
        digest(dict(item)) for item in account["balances"]
    ]
    for group, rows in delta.items():
        if group == "wallets":
            expected = [[journal.trade.venue_identity, item["currency"]] for item in account["balances"]]
        elif group == "orders":
            expected = [order["venue_order_id"]]
        elif group in ("fills", "assets", "fees"):
            expected = [journal.trade.venue_identity]
        else:
            expected = []
        assert [row["id"] for row in rows] == [
            digest([account["account_id"], group, key]) for key in expected
        ]
        assert all(row["at_ms"] == boundary for row in rows)
    from tests.v4.platform.fixtures.synthetic_accounting import ledger

    balances = [[*key, ledger._decimal_text(amount)] for key, amount in sorted(journal.balances.items())]
    assert delta["assets"][0]["sha256"] == digest([journal.watermark, balances])
    assert list(source["stops"].values()) == [stop]
    raw, rows = map(canonical_json_bytes, (source, target))
    pins = [sha256(doc).hexdigest() for doc in (raw, rows)]
    assert compare_restore(raw, pins[0], rows, pins[1]) == {
        "source_sha256": pins[0], "target_sha256": pins[1],
        "appended": {
            "assets": 1, "cashflows": 0, "fees": 1, "fills": 1,
            "funding": 0, "orders": 0, "wallets": 2,
        },
        "entry_admission": "DENY", "restore_authorized": False,
    }


def test_random_event_uuid_is_not_an_accounting_key():
    first = execute("0.250000")
    second = execute("0.250000")
    assert first.executions[0].native_event_id != second.executions[0].native_event_id
    assert first.summary_sha256 == second.summary_sha256
    assert replay(first).watermark == replay(second).watermark


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("quoted", [False, True])
def test_spot_account_cut_is_required_before_reconcile_receipt(size, quoted):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    run = execute(size, quoted=quoted)
    pages = fixture.restart_pages(run)
    result, protection, decision = fixture.assess_restart(run, pages)
    _, _, receipt, _ = fixture.lifecycle_observation(run, pages, pending=False)
    assert result["account_coverage_complete"] is True
    assert receipt["state"] == "verified"
    assert not decision["entry_ready"] and not protection["all_legs_qualified"]
    assert not result["venue_mutation"] and not result["cancel_enabled"]


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("quoted", [False, True])
def test_spot_account_cut_observes_cache_and_exact_payloads(monkeypatch, size, quoted):
    from hashlib import sha256
    from ntv4.validation.canonical import canonical_json_bytes
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    native = fixture.native
    make_runner = native.DeterministicSimulationRunner
    extra = native.synthetic_instrument("BETAUSD", "BETA")

    def populated(*args, **kwargs):
        runner = make_runner(*args, **kwargs)
        runner.engine.cache.add_instrument(extra)
        return runner

    monkeypatch.setattr(native, "DeterministicSimulationRunner", populated)
    run = execute(size, quoted=quoted)
    assert run.cached_instruments == ("ALPHAUSD.XEUR", str(extra.id))
    assert run.spot_inventory["selected_instruments"] == ["ALPHAUSD.XEUR"]
    result, _, _ = fixture.assess_restart(run, fixture.restart_pages(run))
    assert result["account_coverage_complete"]
    for stream, rows in (
        ("account", run.native_accounting), ("orders", run.orders),
        ("fills", run.fills), ("positions", run.positions),
    ):
        row, = rows
        digest = sha256(canonical_json_bytes(dict(row))).hexdigest()
        for reports in (result["records_by_stream"], run.spot_inventory["reports"]):
            report, = reports[stream]
            assert report["report_sha256"] == digest


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
def test_complete_reconciliation_is_not_protection(size):
    from tests.v4.platform.fixtures.synthetic_accounting import assess_restart, restart_pages

    run = execute(size)
    pages = restart_pages(run)
    evidence, coverage, decision = assess_restart(run, pages)
    assert evidence["outcome"] == "attested" and evidence["complete"] is True
    assert evidence["observe_only"] is True and evidence["venue_mutation"] is False
    assert evidence["cancel_enabled"] is False
    assert evidence["generation"] == run.summary_sha256
    rows = evidence["records_by_stream"]
    assert rows["account"][0]["identity"] == run.native_accounting[0]["account_id"]
    assert rows["orders"][0]["identity"] == run.orders[0]["venue_order_id"]
    assert rows["fills"][0]["identity"] == replay(run).trade.trade_id
    assert rows["positions"][0]["identity"] == run.positions[0]["position_id"]
    assert rows["protection"] == []
    assert coverage["missing_position_ids"] == [run.positions[0]["position_id"]]
    assert coverage["all_legs_qualified"] is False and coverage["venue_mutation"] is False
    assert decision["reason"] == "protection_not_attested"
    assert decision["entry_ready"] is False and decision["desired_state"] == "REDUCING"
    assert decision["venue_mutation"] is False


@pytest.mark.parametrize("size,status", [("0.250000", "FILLED"), ("1.000000", "CANCELED")])
def test_lifecycle_observation_verifies_only_the_capture(size, status):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    run = execute(size)
    assert run.orders[0]["order_status"] == status
    record, = run.executions
    pages = fixture.restart_pages(run)
    result = fixture.lifecycle_observation(run, pages, pending=False)
    history, evidence, receipt, restart = result
    assert [row["lifecycle_state"] for row in history] == [
        "queued", "claimed", "dispatched", "verified",
    ]
    assert [row["version"] for row in history] == [0, 1, 2, 3]
    assert "claimant" not in history[0]
    assert {row["claimant"] for row in history[1:]} == {"synthetic-observer"}
    assert {row["command_id"] for row in history} == {receipt["command_id"]}
    assert evidence == {
        "command_id": receipt["command_id"], "outcome": "verified",
        "evidence_type": "reconciliation", "generation": run.summary_sha256,
        "complete": True, "uncertain_commands": 0, "open_orders": [],
        "open_positions": [record.position_id], "protection": [],
        "entry_ready": False, "venue_mutation": False,
    }
    assert receipt["receipt_type"] == "command" and receipt["command"] == "RECONCILE"
    assert receipt["correlation_id"] == record.native_event_id
    assert receipt["as_of_ms"] == record.ts_event_ns // 1_000_000
    assert receipt["state"] == "verified" and receipt["reason"] is None
    assert receipt["outcome"] == {"type": "VERIFIED", "known": True}
    assert restart["reason"] == "protection_not_attested"
    assert restart["outcome"] in {"failed", "blocked"}
    assert "dispatch" not in restart and not restart.get("native_state_preserved")
    assert restart["desired_state"] == "REDUCING" and restart["entry_ready"] is False
    assert restart["venue_mutation"] is False
    assert fixture.lifecycle_observation(run, pages, pending=False) == result


@pytest.mark.parametrize("reduce_leg", [None, "LONG", "SHORT"])
def test_native_hedging_preserves_each_leg_and_journal_identity(reduce_leg):
    from ntv4.validation.canonical import load_json_strict
    from tests.v4.platform.fixtures.synthetic_hedging import hedged_run

    from nautilus_trader.model.events import OrderFilled
    from nautilus_trader.model.instruments import CryptoPerpetual

    run, events, native = hedged_run(reduce_leg)
    assert native.bypassed is False
    instrument = native.instrument
    assert isinstance(instrument, CryptoPerpetual)
    assert str(instrument.id) == "ALPHAUSDT-PERP.XEUR"
    assert not instrument.is_inverse
    assert str(instrument.base_currency) == "ALPHA"
    assert str(instrument.quote_currency) == str(instrument.settlement_currency) == "USDT"
    summary = load_json_strict(run.summary_bytes)
    assert summary["actor_projection"] == run.actor_projection == {"reduce_leg": reduce_leg}
    for key in ("orders", "fills", "positions", "native_accounting"):
        assert summary[key] == list(getattr(run, key))
    account = summary["native_account_configuration"]
    assert account["market_type"] == "futures"
    assert account["account_type"] == "MARGIN"
    assert account["base_currency"] == "USDT"
    assert account["oms_type"] == "HEDGING"
    assert len(run.positions) == 2
    positions = {p["side"]: p for p in run.positions}
    assert set(positions) == {"LONG", "SHORT"}
    long, short = (positions[k]["position_id"] for k in ("LONG", "SHORT"))
    assert long and short and long != short
    for side, leg in positions.items():
        reduced = side == reduce_leg
        assert leg["instrument_id"] == str(instrument.id)
        assert leg["quantity"] == ("0.750000" if reduced else "1.000000")
        assert leg["realized_pnl"] == ("-0.12500000 USDT" if reduced else "-0.10000000 USDT")
        assert leg["ts_closed_ns"] is None
    targets = [(long, "BUY"), (short, "SELL")]
    if reduce_leg:
        opposite = "SHORT" if reduce_leg == "LONG" else "LONG"
        baseline, _, _ = hedged_run(None)
        assert positions[opposite] == next(p for p in baseline.positions if p["side"] == opposite)
        targets.append((positions[reduce_leg]["position_id"], "SELL" if reduce_leg == "LONG" else "BUY"))

    assert len({e.native_event_id for e in events}) == len(targets)
    assert len({e.payload["venue_trade_id"] for e in events}) == len(targets)
    assert len({e.client_order_id for e in events}) == len(targets)
    assert len({e.venue_order_id for e in events}) == len(targets)
    rows = zip(targets, native.orders, run.orders, run.fills, events, strict=True)
    for index, ((target, side), source, order, fill, event) in enumerate(rows):
        reduction = index == 2
        quantity = "0.250000" if reduction else "1.000000"
        (execution,) = (item for item in source.events if isinstance(item, OrderFilled))
        assert source.is_reduce_only is reduction
        assert event.native_event_id == str(execution.id)
        assert event.event_type == "ORDER_FILLED" and not event.reconciliation
        assert event.account_id == str(execution.account_id) == "XEUR-001"
        assert event.strategy_id == str(execution.strategy_id) == "_HedgeActor-000"
        assert event.attribution_state == "OWNED"
        assert event.protection_state == ("MANAGED" if reduction else "NONE")
        assert event.payload["venue_trade_id"] == fill["trade_id"] == str(execution.trade_id)
        assert event.payload["last_qty"] == fill["last_quantity"] == str(execution.last_qty) == quantity
        assert event.payload["last_px"] == fill["last_price"] == str(execution.last_px) == "100.00"
        assert order["filled_quantity"] == order["quantity"] == quantity
        assert order["order_status"] == "FILLED" and order["time_in_force"] == "IOC"
        assert order["order_side"] == fill["order_side"] == side
        assert event.position_id == str(execution.position_id) == target
        assert event.instrument_id == str(instrument.id)
        for key in ("client_order_id", "venue_order_id", "position_id", "instrument_id"):
            assert order[key] == fill[key] == getattr(event, key) == str(getattr(execution, key))
        assert fill["commission"] == str(execution.commission) == (
            "0.02500000 USDT" if reduction else "0.10000000 USDT"
        )
    (wallet,) = run.native_accounting
    assert wallet["account_id"] == "XEUR-001" and wallet["account_type"] == "MARGIN"
    assert wallet["balances"] == [{
        "currency": "USDT",
        "free": "391.02500000 USDT" if reduce_leg else "389.80000000 USDT",
        "locked": "8.75000000 USDT" if reduce_leg else "10.00000000 USDT",
        "total": "399.77500000 USDT" if reduce_leg else "399.80000000 USDT",
    }]
    assert wallet["commissions"] == [{
        "currency": "USDT", "money": "0.22500000 USDT" if reduce_leg else "0.20000000 USDT",
    }]


def test_input_admission_binds_actual_quote_bar_and_native_run(monkeypatch):
    from ntv4.marketdata.readiness import ReadinessStatus
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    inputs, evidence = fixture.feed_case()
    quote, bar = inputs
    data = fixture.native._data_requirements()
    assert evidence.data_requirements_id == data.requirements_id
    assert evidence.provider_adapter_id == data.provider_adapter_id
    assert evidence.provider_capability_id == data.provider_capability_id
    assert evidence.source_binding_id == data.source_binding_id
    assert [quote.stream_id, bar.stream_id] == ["synthetic_usd_quote", "synthetic_usd_5m"]
    assert {s.stream_id for s in evidence.subscriptions if s.active} == {quote.stream_id, bar.stream_id}
    assert all(s.observed_open_ns == (0,) and s.warmup_observations == 1 for s in evidence.streams)
    calls = []
    original = fixture.native._run

    def record(actor, instruments, actual):
        assert len(actual) == 2 and actual[0] is quote and actual[1] is bar
        calls.append(actor)
        return original(actor, instruments, actual)

    monkeypatch.setattr(fixture.native, "_run", record)
    receipt, run = fixture.execute_ready("0.250000", inputs, evidence)
    assert receipt.status is ReadinessStatus.READY and receipt.activation_allowed
    assert not receipt.reasons and len(calls) == 1
    assert run.input_order_keys == (
        ("300000000000", "0", "ALPHAUSD.XEUR", "0"),
        ("300000000000", "1", "ALPHAUSD.XEUR", "1"),
    )
    assert len(run.executions) == len(run.fills) == 1
    journal = replay(run)
    assert journal.trade.trade_id == run.executions[0].payload["venue_trade_id"]
    rows = projection_to_export_rows(project(journal))
    assert Decimal(next(row["value"] for row in rows if row["metric"] == "net_pnl")) == Decimal("0.2244")


@pytest.mark.parametrize("size,price,pct,drawdown", [
    ("0.250000", "101", "0.055", "0"),
    ("1.000000", "101", "0.1125", "0"),
    ("0.250000", "100", "-0.0075", "-0.0306"),
    ("1.000000", "100", "-0.0125", "-0.051"),
])
def test_marked_wallet_ties_native_fill_to_performance(size, price, pct, drawdown):
    from tests.v4.platform.fixtures.synthetic_accounting import execute_ready, feed_case, marked_wallet

    _, run = execute_ready(size, *feed_case())
    journal = replay(run)
    rows = projection_to_export_rows(project(journal, mark_price=Decimal(price)))
    result = marked_wallet(run, rows, mark_price=Decimal(price))
    assert result.status == "COMPLETE" and result.breach_cut is None
    assert result.method == "nt-v4-marked-equity/1"
    assert result.epoch.scope_id == "XEUR-001"
    assert result.epoch.epoch_id == "synthetic:1"
    assert result.epoch.reference_equity == Decimal("408")
    assert result.epoch.source_generation == run.summary_sha256
    assert result.epoch.journal_watermark == journal.watermark
    assert result.as_of_ms == journal.trade.event_time_ms
    assert result.return_pct == Decimal(pct)
    assert result.index == Decimal(1) + Decimal(pct) / 100
    assert result.high_water == max(Decimal(1), result.index)
    assert result.drawdown == result.max_drawdown == Decimal(drawdown)
    assert result.drawdown_pct == result.max_drawdown_pct == min(Decimal(0), Decimal(pct))


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("risk_stop", [False, True])
def test_incident_hold_survives_verified_alert(size, risk_stop):
    from hashlib import sha256

    from ntv4.validation.canonical import canonical_json_bytes
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    run = execute(size)
    event, = run.executions
    pages = fixture.restart_pages(run)
    alert = fixture.incident_alert(run)
    identity = ["UNPROTECTED", run.summary_sha256, event.fingerprint, event.position_id]
    assert alert["alert_id"] == sha256(canonical_json_bytes(identity)).hexdigest()
    assert alert["raised_at_ms"] == event.ts_event_ns // 1_000_000
    assert alert["severity"] == "critical"
    result = fixture.incident_hold(run, pages, alert, pending=False, risk_stop=risk_stop)
    assert result == fixture.incident_hold(run, pages, fixture.incident_alert(run), pending=False, risk_stop=risk_stop)
    observation, restart, supervisor, delivery = result
    assert observation["open_positions"] == [event.position_id]
    assert observation["protection"] == []
    assert observation["outcome"] == "verified"
    assert restart["outcome"] == "blocked" and restart["entry_ready"] is False
    assert delivery["outcome"] == "VERIFIED" and delivery["activation_allowed"] is True
    assert delivery["alert_id"] == alert["alert_id"]
    assert delivery["venue_mutation"] is delivery["auto_remediation"] is False
    attempt_id = sha256(canonical_json_bytes(["attempt", alert["alert_id"]])).hexdigest()
    assert delivery["delivery_attempts"] == [
        {"channel": "synthetic", "result": "delivered", "receipt_id": attempt_id}
    ]
    assert delivery["escalation"] == [{"recipient": "synthetic-secondary", "result": "delivered"}]
    restart_id = sha256(canonical_json_bytes(["RESTART", observation["command_id"]])).hexdigest()
    assert supervisor["command_id"] == restart_id
    assert supervisor["outcome"] == "DENY" and supervisor["entry_admission"] == "DENY"
    assert supervisor["desired_state"] == ("KILLED" if risk_stop else "REDUCING")
    assert supervisor["exit_and_protection"] == "CONTINUE_MANAGED"
    assert "dispatch" not in supervisor and supervisor["venue_mutation"] is False


@pytest.mark.parametrize("size,fee", [("0.250000", "0.03"), ("1.000000", "0.05")])
@pytest.mark.parametrize("quoted", [False, True])
def test_full_capture_matches_native_cost_and_input_cut(size, fee, quoted):
    from hashlib import sha256

    run = execute(size, quoted=quoted)
    journal = replay(run)
    assert journal.trade.commission == Decimal(fee)
    assert journal.trade.event_time_ms == 300_000
    assert len(run.input_order_keys) == (2 if quoted else 1)
    assert journal.generation == sha256(run.summary_bytes).hexdigest()


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
def test_fee_conservation_across_journal_cut(size):
    from dataclasses import replace
    from decimal import localcontext

    from tests.v4.platform.fixtures.synthetic_accounting import ledger

    run = execute(size)
    journal = replay(run)
    with localcontext() as context:
        context.prec = 1
        total = ledger.sum_exact_amounts(
            ledger.ExactAmount.known(value) for value in (journal.owner_amount, journal.rounding)
        )
    assert total.value == journal.fee.amount
    rows = projection_to_export_rows(project(journal))
    assert Decimal(next(row["value"] for row in rows if row["metric"] == "fees")) == total.value
    assert projection_to_export_rows(project(replay(run))) == rows
    assert projection_to_export_rows(project(replace(journal, inventory=object()))) == rows


@pytest.mark.parametrize("leg", [None, "LONG", "SHORT"])
def test_hedge_fee_rebuild_matches_native_wallet_and_report(leg):
    from nui.sdk import pnl_calculator as pnl
    from hashlib import sha256

    from nautilus_trader.model.events import OrderFilled
    from ntv4.validation.canonical import canonical_json_bytes
    from tests.v4.platform.fixtures import synthetic_hedging as hedge
    from tests.v4.platform.fixtures.synthetic_accounting import ledger

    run, executions, native = hedge.hedged_run(leg)
    rows = hedge.hedge_fee_journal(run, executions, native)
    journal = tuple(event for _, source, owner in rows for event in (source, owner))
    assert len(rows) == (3 if leg else 2)
    assert len({e.idempotency_key for e in journal}) == len(journal)
    sides = ["LONG", "SHORT"] + ([leg] if leg else [])
    for side, (proof, fee, owned), event, order, observation in zip(
        sides, rows, executions, native.orders, run.fills, strict=True,
    ):
        fill, = (item for item in order.events if isinstance(item, OrderFilled))
        assert proof.commission_amount == fill.commission.as_decimal()
        assert fee.amount == fill.commission.as_decimal().copy_negate()
        assert fee.source_payload_hash == sha256(canonical_json_bytes(dict(observation))).hexdigest()
        assert str(fill.trade_id) == observation["trade_id"] == proof.venue_trade_id
        assert proof.position_side == side
        assert proof.venue_trade_id == event.payload["venue_trade_id"]
        assert proof.strategy_id == event.strategy_id == "_HedgeActor-000"
        assert fee.event_type == "COMMISSION" and fee.asset == fee.currency == "USDT"
        assert fee.amount == -proof.commission_amount
        assert owned.reclassifies_identity == fee.idempotency_key
        assert fee.event_time_ms == event.ts_event_ns // 1_000_000

    rebuilt = ledger.rebuild_projection(journal)
    assert ledger.rebuild_projection(reversed(journal)).content_hash == rebuilt.content_hash
    assert all(not rebuilt.apply(e) for e in journal)
    assert rebuilt.balance("HOUSE", ledger.HOUSE_UNATTRIBUTED, "COMMISSION", "USDT", "USDT") == 0
    fees = rebuilt.balance("STRATEGY", "_HedgeActor-000", "COMMISSION", "USDT", "USDT")
    wallet, = run.native_accounting
    assert fees == Decimal(wallet["balances"][0]["total"].split()[0]) - Decimal(400)
    assert fees == -Decimal(wallet["commissions"][0]["money"].split()[0])
    assert fees == sum(Decimal(p["realized_pnl"].split()[0]) for p in run.positions)

    # Commission component only. No inferred funding, marks or admission proof.
    facts = tuple(pnl.JournalFact(
        fee.idempotency_key, fee.source_identity, proof.strategy_id, fee.event_type,
        fee.amount, fee.asset, fee.event_time_ms, fee.source_payload_hash, run.summary_sha256,
    ) for proof, fee, _ in rows)
    report = pnl.calculate(pnl.CalculatorInput(
        facts[-1].event_time_ms, rebuilt.content_hash, run.summary_sha256, facts,
    ))
    assert report.status == "INCOMPLETE" and not report.metrics["capital"].known
    assert report.metrics["fees"].value == fees
    assert report.metrics["realized_pnl"].value == 0
    other = hedge.hedge_fee_journal(*hedge.hedged_run(leg))
    assert [(s.content_hash, o.content_hash) for _, s, o in other] == [
        (s.content_hash, o.content_hash) for _, s, o in rows
    ]


def test_native_resting_stops_bind_opposite_legs_in_the_cache():
    from nautilus_trader.model.events import OrderAccepted, OrderFilled
    from tests.v4.platform.fixtures.synthetic_hedging import hedged_run
    from tests.v4.platform.test_restart_state import reconciler

    run, events, capture = hedged_run(None, protect=("LONG", "SHORT"))
    repeat, _, second = hedged_run(None, protect=("LONG", "SHORT"))
    assert run.summary_bytes == repeat.summary_bytes
    assert not capture.bypassed and not second.bypassed
    assert len(run.orders) == 4 and len(run.fills) == len(events) == 2
    assert len(capture.resting) == len(second.resting) == 2
    positions = {p["position_id"]: p for p in run.positions}
    assert len(positions) == 2 and {p["side"] for p in run.positions} == {"LONG", "SHORT"}
    assert set(positions) == {event.position_id for event in events}
    assert {str(pos.id) for _, pos in capture.resting} == set(positions)
    rows = {o["client_order_id"]: o for o in run.orders}
    assert len(rows) == 4
    for stop, position in capture.resting:
        row = rows[str(stop.client_order_id)]
        leg = positions[str(position.id)]
        assert position.is_open and leg["ts_closed_ns"] is None
        assert str(stop.account_id) == str(position.account_id) == "XEUR-001"
        assert stop.strategy_id == position.strategy_id
        assert stop.instrument_id == position.instrument_id == capture.instrument.id
        assert row["order_type"] == "STOP_MARKET" and row["time_in_force"] == "GTC"
        assert stop.is_open and stop.is_reduce_only
        assert stop.venue_order_id is not None
        assert row["venue_order_id"] == str(stop.venue_order_id)
        assert row["order_status"] == "ACCEPTED"
        assert sum(isinstance(e, OrderAccepted) for e in stop.events) == 1
        assert not any(isinstance(e, OrderFilled) for e in stop.events)
        assert stop.quantity == stop.leaves_qty == position.quantity
        assert row["quantity"] == leg["quantity"] == "1.000000"
        closing, trigger = ("SELL", "80.00") if leg["side"] == "LONG" else ("BUY", "120.00")
        assert row["order_side"] == closing and str(stop.trigger_price) == trigger
    evidence = capture.stop_inventory(run)
    assert evidence == second.stop_inventory(run)
    coverage = reconciler.evaluate_native_protection_coverage(
        **evidence, generation=run.summary_sha256, reconciliation_complete=True,
    )
    assert coverage["all_legs_qualified"] and coverage["complete"]
    assert set(coverage["qualified_position_ids"]) == set(positions)
    assert not coverage["missing_position_ids"] and not coverage["venue_mutation"]


@pytest.mark.parametrize("low,high,closed", [
    ("80.01", "119.99", ()),
    ("79.00", "110.00", ("LONG",)),
    ("90.00", "121.00", ("SHORT",)),
    ("79.00", "121.00", ("LONG", "SHORT")),
])
@pytest.mark.parametrize("legs", [("LONG", "SHORT"), ("SHORT", "LONG")])
def test_native_stop_fills_follow_their_own_legs(monkeypatch, low, high, closed, legs):
    from nautilus_trader.model.data import Bar
    from nautilus_trader.model.events import OrderAccepted, OrderFilled
    from nautilus_trader.model.objects import Price
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    original = hedge.synthetic_bar

    def crossing_bar(*args, **kwargs):
        kind, bar = original(*args, **kwargs)
        if bar.ts_event != 1_200_000_000_000:
            return kind, bar
        return kind, Bar(
            kind, bar.open, Price.from_str(high), Price.from_str(low),
            bar.close, bar.volume, bar.ts_event, bar.ts_init,
        )

    monkeypatch.setattr(hedge, "synthetic_bar", crossing_bar)
    run, events, capture = hedge.hedged_run(None, protect=legs)
    repeat, _, _ = hedge.hedged_run(None, protect=legs)
    assert run.summary_bytes == repeat.summary_bytes
    assert capture.bypassed is False
    assert len(run.orders) == 4 and len(run.fills) == 2 + len(closed)
    assert len(events) == len(capture.orders) == len(run.fills)
    fills = {f["trade_id"]: f for f in run.fills}
    assert len(fills) == len(events) == len({e.payload["venue_trade_id"] for e in events})
    positions = {p["position_id"]: p for p in run.positions}
    assert len(positions) == 2
    remaining = set(legs) - set(closed)
    assert {p.side.name for p in capture.positions} == remaining
    assert {p.side.name for _, p in capture.resting} == remaining
    assert len(capture.positions) == len(capture.resting) == len(remaining)
    assert all(o.is_reduce_only and o.status.name == "ACCEPTED" for o, _ in capture.resting)
    openings = {e.position_id: leg for e, leg in zip(events[:2], ("LONG", "SHORT"), strict=True)}
    assert set(openings) == set(positions)
    assert len({e.native_event_id for e in events}) == len(events)
    for stop, position in capture.resting:
        assert any(position is p for p in capture.positions)
        target = str(position.id)
        assert openings[target] == positions[target]["side"] == position.side.name
        assert positions[target]["ts_closed_ns"] is None
        assert positions[target]["quantity"] == str(position.quantity) == "1.000000"
        assert stop.quantity == stop.leaves_qty == position.quantity
        assert not any(isinstance(e, OrderFilled) for e in stop.events)
    assert {openings[e.position_id] for e in events[2:]} == set(closed)
    for order, event in zip(capture.orders, events, strict=True):
        native, = (e for e in order.events if isinstance(e, OrderFilled))
        row = fills[event.payload["venue_trade_id"]]
        assert event.native_event_id == str(native.id)
        assert row["trade_id"] == str(native.trade_id)
        assert row["position_id"] == event.position_id == str(native.position_id)
        assert row["client_order_id"] == event.client_order_id == str(order.client_order_id)
        if order.order_type.name == "STOP_MARKET":
            assert sum(isinstance(e, OrderAccepted) for e in order.events) == 1
            assert order.is_reduce_only and event.protection_state == "MANAGED"
            leg = openings[event.position_id]
            assert row["order_side"] == ("SELL" if leg == "LONG" else "BUY")
            assert row["last_quantity"] == event.payload["last_qty"] == "1.000000"
            assert row["last_price"] == event.payload["last_px"] == str(order.trigger_price)
            assert positions[event.position_id]["side"] == "FLAT"
            assert positions[event.position_id]["quantity"] == "0.000000"
    if closed:
        with pytest.raises(ValueError, match="inventory"):
            capture.stop_inventory(run)
        with pytest.raises(ValueError, match="inventory|ambiguous hedge fee leg"):
            hedge.hedge_fee_journal(run, events, capture)

@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("age,fx,status,reasons", [
    (0, True, "INCOMPLETE", []),
    (30_001, True, "STALE", ["valuation is stale"]),
    (0, False, "INCOMPLETE", ["reporting-currency conversion is missing"]),
])
def test_native_export_preserves_report(size, age, fx, status, reasons):
    envelope = project(replay(execute(size)), mark_age=age, conversion=fx)
    payload = envelope["payload"]
    assert payload["status"] == status and payload["reasons"] == reasons
    rows = projection_to_export_rows(envelope)
    assert len(rows) == len(payload["metrics"]) == 19
    assert {row["metric"] for row in rows} == set(payload["metrics"])
    for row in rows:
        assert row["status"] == status and row["reasons"] == reasons
        assert row["metric_state"] == payload["metrics"][row["metric"]]["state"]
        assert row["state"] == envelope["state"] == "fresh"
    assert len({id(item["reasons"]) for item in [payload, *rows]}) == len(rows) + 1
    rows[0]["reasons"].append("local edit")
    assert payload["reasons"] == reasons
    assert all(row["reasons"] == reasons for row in rows[1:])

def test_onboarded_minute_cut_drives_one_native_fill(monkeypatch):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    bars, command = fixture.minute_case()
    assert len(bars) == 5
    calls, consumed, built = [], [], []
    original = fixture.native._run
    builder = fixture.BarBuilder

    class RecordingBuilder:
        def __init__(self, *args):
            self.native = builder(*args)

        def update_bar(self, bar, volume, ts_init):
            assert volume == bar.volume and ts_init == bar.ts_init
            consumed.append(bar)
            self.native.update_bar(bar, volume, ts_init)

        def build(self, *args):
            built.append(self.native.build(*args))
            return built[-1]

    monkeypatch.setattr(fixture, "BarBuilder", RecordingBuilder)

    def capture(actor, instruments, inputs):
        from tests.v4.platform.fixtures.synthetic_order_actor import SyntheticOrderActor

        assert type(actor) is SyntheticOrderActor
        assert str(actor.target_instrument_id) == "ALPHAUSD.XEUR"
        assert str(actor.bar_type) == "ALPHAUSD.XEUR-5-MINUTE-LAST-EXTERNAL"
        assert actor.quantity == "0.250000"
        calls.append(inputs)
        return original(actor, instruments, inputs)

    monkeypatch.setattr(fixture.native, "_run", capture)
    onboarding, readiness, run = fixture.execute_minutes(bars, command)
    assert onboarding["outcome"] == "ALLOW" and onboarding["entry_admission"] == "DENY"
    assert onboarding["deployment"] == "DISABLED_SYNTHETIC_ONLY"
    assert onboarding["runtime_effect"] is onboarding["venue_mutation"] is False
    assert onboarding["evidence_sha256"] == command["expected_evidence_sha256"]
    assert onboarding["manifest_sha256"] == "04d656fd424153e3a2fe336ab09f71332794d80a7627afece9244cd661f98434"
    assert onboarding["identity_sha256"] == "8bb9457e1838bd9fa38cb0ef169a769212fc8a38a55aa5522ab0d089e9a2c6d0"
    assert onboarding["source_sha256"] == "29d31e802f439ed26b3db1c9f997c650565c1e3edf7051177e92dd3550b5d5db"
    assert onboarding["config_sha256"] == "169c45aea02e8109c4c302cc5f8b4c506a1c681301492a5f72b942714d790e4a"
    assert "materials" not in onboarding
    assert readiness.activation_allowed and not readiness.reasons
    inputs, = calls
    assert len(consumed) == len(bars) and all(a is b for a, b in zip(consumed, bars, strict=True))
    aggregate, = built
    assert len(inputs) == 2 and inputs[1].data is aggregate
    assert aggregate == fixture.feed_case()[0][1].data
    assert len(run.fills) == len(run.executions) == 1
    rows = projection_to_export_rows(project(replay(run)))
    assert len(rows) == 19
    assert Decimal(next(r["value"] for r in rows if r["metric"] == "net_pnl")) == Decimal("0.2244")


def test_hedge_account_requires_all_native_reports_and_loaded_instrument():
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    run, _, capture = hedge.hedged_run(None, protect=("LONG", "SHORT"))
    assert capture.cached_instruments == ("ALPHAUSDT-PERP.XEUR",)
    expected = hedge.expected_hedge_reports()
    check = capture.account_coverage(run, expected)
    assert check["account_coverage_complete"] is True
    assert check["generation"] == run.summary_sha256
    assert check["account_uid"] == "XEUR-001" and check["account_mode"] == "HEDGING"
    assert check["observe_only"] and not check["venue_mutation"] and not check["cancel_enabled"]
    assert {s: len(rows) for s, rows in check["records_by_stream"].items()} == {
        "account": 1, "orders": 4, "fills": 2, "positions": 2, "protection": 2,
    }
    assert expected == hedge.expected_hedge_reports()


def test_hedge_account_observes_actual_native_cache(monkeypatch):
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    # Populate a real second cache entry, without trading it or adding
    # it to the selected inventory. A literal copy of selection would lie.
    original = hedge._runner
    extra = hedge.native.synthetic_instrument("BETAUSD", "BETA")

    def with_extra_instrument():
        runner = original()
        runner.engine.cache.add_instrument(extra)
        return runner

    monkeypatch.setattr(hedge, "_runner", with_extra_instrument)
    run, _, capture = hedge.hedged_run(None, protect=("LONG", "SHORT"))
    assert capture.cached_instruments == ("ALPHAUSDT-PERP.XEUR", str(extra.id))
    assert capture.account_coverage(run, hedge.expected_hedge_reports())["account_coverage_complete"]


def test_hedge_account_report_digests_cover_each_native_payload():
    from hashlib import sha256
    from ntv4.validation.canonical import canonical_json_bytes
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    run, _, capture = hedge.hedged_run(None, protect=("LONG", "SHORT"))
    expected = hedge.expected_hedge_reports()
    check = capture.account_coverage(run, expected)
    for stream, rows, key in (
        ("account", run.native_accounting, "account_id"),
        ("orders", run.orders, "venue_order_id"),
        ("fills", run.fills, "trade_id"),
        ("positions", run.positions, "position_id"),
        ("protection", run.actor_projection["stop_links"], "client_order_id"),
    ):
        digests = {row[key]: sha256(canonical_json_bytes(dict(row))).hexdigest() for row in rows}
        for reports in (expected, check["records_by_stream"]):
            assert {r["identity"]: r["report_sha256"] for r in reports[stream]} == digests


@pytest.mark.parametrize("price,pending,within", [
    ("119.49", "955.92", True), ("119.50", "956", True), ("119.51", "956.08", False),
])
def test_hedge_gross_replays_both_native_legs(price, pending, within):
    from hashlib import sha256
    from ntv4.validation.canonical import canonical_json_bytes
    from nui.sdk import pnl_calculator as pnl
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    run, events, capture = hedge.hedged_run(None, protect=("LONG", "SHORT"))
    cut, evidence = hedge.hedge_gross_inputs(run, events, capture, price)
    assert cut.source_generation == run.summary_sha256
    wallet, = run.native_accounting
    balance, = wallet["balances"]
    assert cut.capital.source_identity == wallet["account_id"] == "XEUR-001"
    assert cut.capital.payload_hash == sha256(canonical_json_bytes(dict(wallet))).hexdigest()
    assert cut.capital.generation == run.summary_sha256
    assert cut.capital.opening_capital == Decimal(400)
    assert cut.capital.current_capital == Decimal(balance["total"].split()[0]) == Decimal("399.80")
    assert cut.capital.margin_used == Decimal(balance["locked"].split()[0]) == Decimal("10")
    observed = max(stop.ts_last for stop, _ in capture.resting) // 1_000_000
    assert cut.capital.as_of_ms == cut.as_of_ms == observed == 900_000
    assert {p.identity: p.side for p in cut.positions} == {"XEUR-1-001": "LONG", "XEUR-1-002": "SHORT"}
    assert all(p.entry_price == 100 and p.mark_price == Decimal("106.70") for p in cut.positions)
    assert len(cut.journal_facts) == 2
    journal = hedge.hedge_fee_journal(run, events, capture)
    for fact, (proof, fee, _), fill in zip(cut.journal_facts, journal, run.fills, strict=True):
        assert fact.event_time_ms == fee.event_time_ms == int(fill["ts_event_ns"]) // 1_000_000
        assert fact.strategy_id == proof.strategy_id == "_HedgeActor-000"
        assert fact.generation == run.summary_sha256 and fact.currency == fee.currency == "USDT"
        assert fact.source_payload_hash == sha256(canonical_json_bytes(dict(fill))).hexdigest()
        assert fact.identity == fee.idempotency_key and fact.economic_root == fee.source_identity
        assert fact.amount == fee.amount == Decimal("-0.10") and fact.component == "COMMISSION"
        assert fact.source_payload_hash == fee.source_payload_hash
    proposal, = evidence["pending"]
    assert proposal.native_id is None and proposal.remaining == 8 and proposal.price_usdt == Decimal(price)
    assert proposal.client_id not in {o["client_order_id"] for o in run.orders}
    report = pnl.calculate(cut)
    assert report.metrics["unrealized_pnl"].value == 0
    assert report.metrics["net_pnl"].value == Decimal("-0.2")
    result = pnl.calculate_gross_exposure(cut, **evidence)
    assert result.ceilings.policy.e_policy == Decimal("399.8")
    assert result.ceilings.e_admit == Decimal("389.8")
    assert result.ceilings.gross_ceiling == Decimal("1169.4")
    assert result.open_gross == Decimal("213.4")
    assert result.pending_gross == Decimal(pending)
    assert result.gross_after == Decimal("213.4") + Decimal(pending)
    assert result.within_ceiling is within


@pytest.mark.parametrize("client", ["new", "old"])
@pytest.mark.parametrize("instrument", ["BTCUSDT-PERP.BINANCE", "ETHUSDT-PERP.BINANCE"])
@pytest.mark.parametrize("quantity", ["1", "1.00", "2"])
@pytest.mark.parametrize("price", ["942", "942.00", "941", "943"])
def test_native_proposal_binds_initialized_order(client, instrument, quantity, price):
    from nautilus_trader.model.enums import OrderStatus
    from ntv4.risk_admission import evaluate_calculator_bound_admission
    from tests.v4.platform.fixtures import synthetic_accounting as harness
    from tests.v4.test_pf5_financial_admission import _calculator_bound_case

    request, proof, context = _calculator_bound_case()
    order = harness.proposal_order(client=client, instrument=instrument, quantity=quantity, price=price)
    observed = harness.proposal_snapshot(order)
    before = order.to_dict()
    assert order.status == OrderStatus.INITIALIZED and order.event_count == 1
    assert order.venue_order_id is None and order.account_id is None
    assert order.trader_id.value == context["host_config"].livenode_id
    assert order.strategy_id.value == "S1_V1C-001"
    assert before["side"] == "BUY" and before["time_in_force"] == "GTC"
    assert not order.is_reduce_only and not order.is_quote_quantity and not order.is_post_only
    assert order.leaves_qty.as_decimal() == Decimal(quantity)
    assert order.price.as_decimal() == Decimal(price)
    assert order.leaves_qty.precision == -Decimal(quantity).as_tuple().exponent
    assert order.price.precision == -Decimal(price).as_tuple().exponent
    proposal = harness.native_proposal(order)
    assert proposal.client_id == client and proposal.instrument_id == instrument
    assert proposal.native_id is None and proposal.conservative is True
    assert proposal.observed_ms * 1_000_000 == order.ts_init == 19_000_000
    assert (proposal.generation, proposal.source_ref) == ("generation-1", "row:1")
    assert proposal.price_usdt.as_tuple() == Decimal(price).as_tuple()
    assert proposal.remaining.as_tuple() == Decimal(quantity).as_tuple()
    context["expected_proposal"] = proposal
    result = evaluate_calculator_bound_admission(request, proof, **context)
    matches = (client, instrument, quantity, price) == ("new", "BTCUSDT-PERP.BINANCE", "1", "942")
    assert result.entry_admitted is matches and not result.venue_dispatch
    assert result.reason.value == ("ADMITTED_TO_NATIVE_RISK" if matches else "PF5_PROJECTION_NOT_TIED")
    assert harness.proposal_snapshot(order) == observed
    assert order.to_dict() == before and order.event_count == 1
    assert order.status == OrderStatus.INITIALIZED and order.venue_order_id is None
