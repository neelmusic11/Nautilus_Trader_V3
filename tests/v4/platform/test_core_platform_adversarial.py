"""PF11.1 synthetic interruption/ambiguity checks. No service access."""

from dataclasses import replace
from hashlib import sha256

import pytest

from ntv4.validation.canonical import canonical_json_bytes, load_json_strict
from tests.v4.platform.fixtures.synthetic_accounting import execute, ledger, project, replay


@pytest.mark.parametrize("change", [
    "fills", "fees", "assets", "wallets", "orders", "duplicate", "time",
    "account", "epoch", "stop", "uncertain", "posting", "wrong_run",
])
def test_restore_inventory_denies_rehashed_drift(native, change):
    from nui.sdk.restore_delta import compare_restore
    from tests.v4.platform.fixtures.synthetic_accounting import restore_inventory

    args = {"stop": "KILLED", "uncertain_commands": []}
    if change == "uncertain":
        args["uncertain_commands"] = [native.executions[0].client_order_id]
    source = restore_inventory(native, rebuilt=False, **args)
    rebuilt = execute("1.000000" if change == "wrong_run" else "0.250000")
    target = restore_inventory(rebuilt, rebuilt=True, **args)
    rows = target["rows"]
    if change in rows:
        rows[change].pop()
    elif change == "duplicate":
        rows["orders"].append(rows["orders"][0])
    elif change == "time":
        rows["fills"][0]["at_ms"] += 1
    elif change in ("account", "epoch"):
        target["scope"][change] = "b" * 64
    elif change == "stop":
        target["stops"] = dict.fromkeys(target["stops"], "PAUSED")
    elif change == "posting":
        rows["fees"][0]["sha256"] = replay(rebuilt).fee.content_hash
    raw, data = map(canonical_json_bytes, (source, target))
    with pytest.raises(ValueError, match="restore"):
        compare_restore(raw, sha256(raw).hexdigest(), data, sha256(data).hexdigest())


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
def test_restore_inventory_snapshots_unresolved_commands(size):
    from nui.sdk.restore_delta import compare_restore
    from tests.v4.platform.fixtures.synthetic_accounting import restore_inventory

    native = execute(size)
    pending = [native.executions[0].client_order_id]
    args = {"stop": "PAUSED", "uncertain_commands": pending}
    source = restore_inventory(native, rebuilt=False, **args)
    target = restore_inventory(native, rebuilt=True, **args)
    pending.clear()
    raw, data = map(canonical_json_bytes, (source, target))
    with pytest.raises(ValueError, match="restore"):
        compare_restore(raw, sha256(raw).hexdigest(), data, sha256(data).hexdigest())
    assert source["uncertain_commands"] == target["uncertain_commands"] == [
        native.executions[0].client_order_id,
    ]


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("drift", ["missing", "zero", "owner"])
def test_restore_inventory_detects_projection_drift(size, drift, monkeypatch):
    from nui.sdk.restore_delta import compare_restore
    from tests.v4.platform.fixtures import synthetic_accounting as harness

    native = execute(size)
    args = {"stop": "KILLED", "uncertain_commands": []}
    source = harness.restore_inventory(native, rebuilt=False, **args)
    journal = replay(native)
    balances = dict(journal.balances)
    key = ("STRATEGY", harness.OWNER, "COMMISSION", "USDT", "USDT")
    amount = balances.pop(key)
    assert amount != 0
    if drift == "zero":
        balances[key] = amount * 0
    elif drift == "owner":
        balances[("STRATEGY", "wrong", *key[2:])] = amount
    monkeypatch.setattr(harness, "replay", lambda run: replace(journal, balances=balances))
    target = harness.restore_inventory(native, rebuilt=True, **args)
    raw, data = map(canonical_json_bytes, (source, target))
    with pytest.raises(ValueError, match="restore"):
        compare_restore(raw, sha256(raw).hexdigest(), data, sha256(data).hexdigest())


def test_restore_inventory_rejects_contradictory_side(native):
    from tests.v4.platform.fixtures.synthetic_accounting import restore_inventory

    other = replace(native.executions[0], position_side="SHORT")
    with pytest.raises(ValueError, match="side"):
        restore_inventory(
            replace(native, executions=(other,)), rebuilt=False,
            stop="PAUSED", uncertain_commands=[],
        )


def test_native_risk_denial_creates_no_financial_fact():
    native = execute("5.000000", quoted=True)
    assert native.orders[0]["order_status"] == "DENIED"
    assert native.orders[0]["terminal_reason"].startswith("NOTIONAL_EXCEEDS_FREE_BALANCE:")
    account, = native.native_accounting
    assert account["commissions"] == []
    assert account["balances"] == [
        {"currency": "USD", "free": "400.00 USD", "locked": "0.00 USD", "total": "400.00 USD"}
    ]
    assert not native.fills and not native.positions
    denial, = native.executions
    assert denial.event_type == "ORDER_DENIED"
    assert denial.payload["reason"] == native.orders[0]["terminal_reason"]
    with pytest.raises(ValueError, match="one fill"):
        replay(native)


@pytest.fixture
def native():
    return execute("0.250000")


@pytest.mark.parametrize("field", [
    "position_id", "venue_order_id", "client_order_id", "instrument_id", "trade_id",
    "order_side", "last_quantity", "last_price", "commission", "ts_event_ns",
])
def test_mixed_evidence_cannot_attribute(native, field):
    fill = dict(native.fills[0])
    fill[field] = {
        "last_quantity": "0.2", "last_price": "101", "commission": "0.04 USD",
        "ts_event_ns": "300001000000", "order_side": "SELL",
    }.get(field, "unrelated")
    summary = load_json_strict(native.summary_bytes)
    summary["fills"] = [fill]
    raw = canonical_json_bytes(summary)
    reason = {
        "trade_id": "execution record mismatch",
        "commission": "fee evidence mismatch", "last_price": "execution record mismatch",
    }.get(field, "ambiguous native ownership")
    with pytest.raises(ValueError, match=reason):
        replay(replace(native, fills=(fill,), summary_bytes=raw, summary_sha256=sha256(raw).hexdigest()))


def test_detached_projection(native):
    fill = {**native.fills[0], "last_price": "99"}
    with pytest.raises(ValueError, match="detached native projection"):
        replay(replace(native, fills=(fill,)))


@pytest.mark.parametrize("index", range(6))
def test_missing_journal_component(native, monkeypatch, index):
    actual = ledger.spot_trade_journal_events

    def incomplete(*args, **kwargs):
        events = actual(*args, **kwargs)
        return events[:index] + events[index + 1:]

    monkeypatch.setattr(ledger, "spot_trade_journal_events", incomplete)
    with pytest.raises(ValueError, match="incomplete journal"):
        replay(native)


def test_multiple_fills_cannot_silently_select_first(native):
    with pytest.raises(ValueError, match="one fill"):
        replay(replace(native, fills=native.fills * 2))


def test_missing_trade_valuation_not_assumed_parity(native):
    with pytest.raises(ValueError, match="valuation"):
        replay(native, fx=None)


def test_conflicting_replay_refused(native):
    journal = replay(native)
    assert not journal.inventory.apply_trade(journal.trade)
    with pytest.raises(ValueError, match="conflicting spot trade"):
        journal.inventory.apply_trade(replace(journal.trade, raw_payload_hash="f" * 64))


@pytest.mark.parametrize("age,fx,state", [(30_001, True, "STALE"), (0, False, "UNKNOWN")])
def test_unvalued_position_cannot_expose_known_pnl(native, age, fx, state):
    receipt = project(replay(native), mark_age=age, conversion=fx)
    net = receipt["payload"]["metrics"]["net_pnl"]
    assert net["value"] is None and net["state"] == state and net["reason"]


@pytest.mark.parametrize("change", [
    {"account_id": "XEUR-002"}, {"strategy_id": "foreign"}, {"reconciliation": True},
    {"position_id": "other"}, {"venue_order_id": "other"}, {"client_order_id": "other"},
    {"instrument_id": "OTHER.XEUR"}, {"ts_event_ns": 5},
    {"event_type": "ORDER_PARTIALLY_FILLED"},
    {"strategy_id": None, "attribution_state": "EXTERNAL_UNATTRIBUTED"},
])
def test_execution_must_match_native_result(native, change):
    event, = native.executions
    with pytest.raises(ValueError, match="execution record mismatch"):
        replay(replace(native, executions=(replace(event, **change),)))


@pytest.mark.parametrize("count", [0, 2])
def test_missing_or_duplicate_execution_refused(native, count):
    with pytest.raises(ValueError, match="one execution"):
        replay(replace(native, executions=native.executions * count))


@pytest.mark.parametrize("field", ["venue_trade_id", "last_qty", "last_px", "native_strategy_id"])
def test_execution_details_are_mandatory(native, field):
    record, = native.executions
    payload = dict(record.payload)
    del payload[field]
    with pytest.raises(ValueError, match="execution record mismatch"):
        replay(replace(native, executions=(replace(record, payload=payload),)))


def test_consistent_execution_price_does_not_replace_native_average(native):
    fill = {**native.fills[0], "last_price": "101.00"}
    summary = load_json_strict(native.summary_bytes)
    summary["fills"] = [fill]
    raw = canonical_json_bytes(summary)
    record, = native.executions
    event = replace(record, payload={**record.payload, "last_px": "101.00"})
    with pytest.raises(ValueError, match="execution record mismatch"):
        replay(replace(native, fills=(fill,), summary_bytes=raw,
                       summary_sha256=sha256(raw).hexdigest(), executions=(event,)))


def _recapture(native, summary, record):
    raw = canonical_json_bytes(summary)
    return replace(
        native, summary_bytes=raw, summary_sha256=sha256(raw).hexdigest(),
        executions=(record,), **{key: tuple(summary[key]) for key in (
            "orders", "fills", "positions", "native_accounting",
        )},
    )


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("field,bad", [
    ("account_id", "XEUR-002"), ("account_type", "MARGIN"),
    ("venue_order_id", None), ("client_order_id", None), ("trade_id", " "),
    ("event_class", "OrderDenied"), ("event_state", "DENIED"), ("leaves_qty", "0.7"),
    ("time_in_force", "GTC"), ("order_type", "LIMIT"), ("quantity", "1.300000"),
    ("terminal_event_type", "OrderDenied"), ("terminal_reason", "contradiction"),
    ("average_price", float(101).hex()), ("average_open_price", float(101).hex()),
    ("ts_closed_ns", "300000000000"), ("realized_pnl", "0.00 USD"),
    ("duplicate_balance", None), ("total", "0.25000000 EUR"),
    ("free", "1.00 ALPHA"), ("locked", "1.00 ALPHA"),
])
def test_cross_record_contradictions_are_rejected(size, field, bad):
    run = execute(size)
    summary = load_json_strict(run.summary_bytes)
    account, = summary["native_accounting"]
    order, = summary["orders"]
    position, = summary["positions"]
    fill, = summary["fills"]
    record, = run.executions
    if field in ("venue_order_id", "client_order_id"):
        order[field] = fill[field] = bad
        record = replace(record, **{field: bad})
    elif field == "trade_id":
        fill[field] = bad
        record = replace(record, payload={**record.payload, "venue_trade_id": bad})
    elif field in ("event_class", "event_state", "leaves_qty"):
        record = replace(record, payload={**record.payload, field: bad})
    elif field == "duplicate_balance":
        account["balances"].insert(0, {**account["balances"][1], "total": "1.00 USD"})
    elif field in ("free", "locked", "total"):
        account["balances"][0][field] = bad
    elif field in account:
        account[field] = bad
    elif field in order:
        order[field] = bad
    else:
        assert field in position
        position[field] = bad
    with pytest.raises(ValueError, match="execution record mismatch|native balances do not reconcile"):
        replay(_recapture(run, summary, record))


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
def test_consistent_balance_amounts_still_require_trade_tie_out(size):
    run = execute(size)
    summary = load_json_strict(run.summary_bytes)
    cash = next(row for row in summary["native_accounting"][0]["balances"] if row["currency"] == "USD")
    cash["free"] = cash["total"] = "399.99 USD"
    with pytest.raises(ValueError, match="native balances do not reconcile"):
        replay(_recapture(run, summary, run.executions[0]))


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
def test_identical_balance_is_not_an_independent_currency(size):
    run = execute(size)
    summary = load_json_strict(run.summary_bytes)
    rows = summary["native_accounting"][0]["balances"]
    rows.append(dict(rows[0]))
    with pytest.raises(ValueError, match="ambiguous currency"):
        replay(_recapture(run, summary, run.executions[0]))


@pytest.mark.parametrize("fault", [
    "missing_page", "missing_position", "stale", "mixed_generation", "conflict",
    "wrong_fill", "forged_protection", "wrong_watermark", "uncertain",
])
def test_reconciliation_gap_never_implies_flat(native, fault):
    from tests.v4.platform.fixtures.synthetic_accounting import assess_restart, restart_pages

    pages = restart_pages(native)
    parts = {p["stream"]: p for p in pages}
    if fault == "missing_page":
        pages.remove(parts["orders"])
    elif fault == "missing_position":
        parts["positions"]["records"] = []
    elif fault == "stale":
        parts["account"]["stale"] = True
    elif fault == "mixed_generation":
        parts["fills"]["generation"] = "other"
    elif fault == "conflict":
        row, = parts["fills"]["records"]
        parts["fills"]["records"].append({**row, "status": "REVERSED"})
    elif fault == "wrong_fill":
        parts["fills"]["records"][0]["identity"] = "other"
    elif fault == "forged_protection":
        parts["protection"]["records"].append({
            "identity": "new-stop", "position_native_id": native.positions[0]["position_id"],
            "status": "ACTIVE",
        })
    elif fault == "wrong_watermark":
        parts["orders"]["watermark"] = "other"
    evidence, coverage, decision = assess_restart(native, pages, pending=fault == "uncertain")
    assert decision["entry_ready"] is False
    assert decision["desired_state"] == "STOPPED_OR_REDUCING"
    assert decision["reason"] == "reconciliation_incomplete"
    assert coverage["all_legs_qualified"] is False
    assert evidence["venue_mutation"] is False
    assert evidence["observe_only"] is True


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("fault", [
    "pending", "missing_page", "incomplete", "stale", "generation", "account_uid",
    "watermark", "order", "fill", "missing_position", "false_protection",
])
def test_lifecycle_observation_uncertain_never_retries(size, fault):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture
    from tests.v4.platform.test_restart_state import commands

    run = execute(size)
    pages = fixture.restart_pages(run)
    parts = {page["stream"]: page for page in pages}
    _, _, complete, _ = fixture.lifecycle_observation(run, pages, pending=False)
    if fault == "missing_page":
        pages.remove(parts["positions"])
    elif fault == "incomplete":
        parts["orders"]["page_count"] = 2
    elif fault == "stale":
        parts["account"]["stale"] = True
    elif fault in {"generation", "account_uid", "watermark"}:
        parts["fills"][fault] = "other"
    elif fault in {"order", "fill"}:
        parts[fault + "s"]["records"][0]["identity"] = "other"
    elif fault == "missing_position":
        parts["positions"]["records"] = []
    elif fault == "false_protection":
        parts["protection"]["records"] = [{
            "identity": "stop", "position_native_id": run.positions[0]["position_id"],
            "status": "ACTIVE",
        }]
    pending = fault == "pending"
    history, evidence, receipt, restart = fixture.lifecycle_observation(run, pages, pending=pending)
    assert [row["lifecycle_state"] for row in history] == [
        "queued", "claimed", "dispatched", "uncertain",
    ]
    assert history[-1]["version"] == 3
    assert evidence["outcome"] == "uncertain" and evidence["complete"] is False
    assert evidence["uncertain_commands"] == int(pending)
    assert evidence["open_positions"] is None and evidence["open_orders"] is None
    assert evidence["protection"] is None
    assert evidence["entry_ready"] is False and evidence["venue_mutation"] is False
    assert receipt["state"] == "uncertain" and receipt["command"] == "RECONCILE"
    assert receipt["outcome"] == {"type": "UNCERTAIN", "known": False}
    assert receipt["reason"] and restart["reason"] == "reconciliation_incomplete"
    assert restart["outcome"] in {"failed", "blocked"}
    assert "dispatch" not in restart and not restart.get("native_state_preserved")
    assert restart["entry_ready"] is False and restart["desired_state"] == "STOPPED_OR_REDUCING"
    assert history[-1]["command_id"] == evidence["command_id"] == receipt["command_id"]
    record, = run.executions
    intent = ["RECONCILE", run.summary_sha256, record.fingerprint]
    for field in ("command_id", "idempotency_key"):
        expected = sha256(canonical_json_bytes([field, *intent])).hexdigest()
        assert receipt[field] == complete[field] == expected
    assert receipt["correlation_id"] == complete["correlation_id"] == record.native_event_id
    with pytest.raises(commands.InvalidLifecycleTransition):
        commands.transition_lifecycle(history[-1], "dispatched", expected_version=3,
                                      claimant=history[-1]["claimant"])


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("view,key,value", [
    ("native", "oms_type", "HEDGING"), ("native", "account_type", "MARGIN"),
    ("native", "market_type", "perpetual"), ("native", "starting_balance", "500.00 USD"),
    ("native", "allow_cash_borrowing", 0), ("native", "oms_type", None),
    ("requirements", "venue", "OTHER"), ("requirements", "oms_type", "HEDGING"),
    ("requirements", "account_type", "MARGIN"), ("requirements", "starting_balance", "500"),
    ("requirements", "frozen_account", 0),
])
def test_rehashed_account_drift_fails_before_reconciliation(size, view, key, value):
    from tests.v4.platform.fixtures.synthetic_accounting import restart_pages

    run = execute(size)
    summary = load_json_strict(run.summary_bytes)
    config = (
        summary["native_account_configuration"]
        if view == "native" else summary["simulation_requirements"]["account"]
    )
    if value is None:
        del config[key]
    else:
        config[key] = value
    with pytest.raises(ValueError, match="native configuration mismatch"):
        restart_pages(_recapture(run, summary, run.executions[0]))


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("fault", [
    "orders", "fills", "positions", "protection", "uncached", "missing", "account",
    "digest", "generation", "mode", "mutable_cache", "selection", "wrong_profile",
])
def test_spot_account_cut_blocks_receipts_despite_complete_pages(size, fault):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    run = execute(size)
    pages = fixture.restart_pages(run)
    _, _, original, _ = fixture.lifecycle_observation(run, pages, pending=False)
    assert original["state"] == "verified"
    other = "BETAUSD.XEUR"
    inventory = run.spot_inventory
    if fault in {"orders", "fills", "positions", "protection"}:
        inventory["reports"][fault].append(dict(
            identity="unseen", instrument_id=other, report_sha256="e" * 64,
        ))
    elif fault == "uncached":
        run = replace(run, cached_instruments=())
    elif fault == "missing":
        run = replace(run, spot_inventory=None)
    elif fault == "account":
        inventory["account_uid"] = "other"
    elif fault == "digest":
        inventory["reports"]["fills"][0]["report_sha256"] = "f" * 64
    elif fault == "generation":
        inventory["generation"] = "next"
    elif fault == "mode":
        inventory["account_mode"] = "HEDGING"
    elif fault == "mutable_cache":
        run = replace(run, cached_instruments=list(run.cached_instruments))
    elif fault == "selection":
        inventory["selected_instruments"].append(other)
        run = replace(run, cached_instruments=(*run.cached_instruments, other))
    else:
        inventory.update(fixture._spot_inventory(size, True))

    assert pages == fixture.restart_pages(run)
    check, _, restart = fixture.assess_restart(run, pages)
    assert not check["account_coverage_complete"] and not check["complete"]
    assert check["records_by_stream"]["positions"] and not check["venue_mutation"]
    assert not restart["entry_ready"] and restart["reason"] == "reconciliation_incomplete"
    history, evidence, receipt, _ = fixture.lifecycle_observation(run, pages, pending=False)
    assert history[-1]["lifecycle_state"] == receipt["state"] == "uncertain"
    assert receipt["idempotency_key"] == original["idempotency_key"]
    assert evidence["open_positions"] is None and not evidence["venue_mutation"]
    recovery, _ = fixture.interrupted_recovery(run, pages)
    assert "reconciliation_incomplete" in recovery["reasons"]
    assert not recovery["redispatch_allowed"] and not recovery["runtime_effect"]


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("quoted", [False, True])
@pytest.mark.parametrize("change", ["trade_id", "generation"])
def test_spot_account_cut_rejects_coherent_script_replacement(size, quoted, change):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    run = execute(size, quoted=quoted)
    if change == "trade_id":
        summary = load_json_strict(run.summary_bytes)
        summary["fills"][0]["trade_id"] = "XEUR-1-999"
        event, = run.executions
        event = replace(event, payload={**event.payload, "venue_trade_id": "XEUR-1-999"})
        run = _recapture(run, summary, event)
    else:
        # Same records, different capture bytes and matching new generation.
        raw = run.summary_bytes + b" "
        run = replace(run, summary_bytes=raw, summary_sha256=sha256(raw).hexdigest())

    pages = fixture.restart_pages(run)
    run.spot_inventory["generation"] = run.summary_sha256
    if change == "trade_id":
        row, = run.fills
        report, = run.spot_inventory["reports"]["fills"]
        report.update(identity=row["trade_id"], report_sha256=sha256(canonical_json_bytes(dict(row))).hexdigest())
    assert run.spot_inventory["reports"] == {p["stream"]: p["records"] for p in pages}
    result, _, restart = fixture.assess_restart(run, pages)
    assert not result["complete"] and not result["account_coverage_complete"]
    assert restart["reason"] == "reconciliation_incomplete" and not restart["entry_ready"]
    _, _, receipt, _ = fixture.lifecycle_observation(run, pages, pending=False)
    assert receipt["state"] == "uncertain" and receipt["outcome"]["known"] is False


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("missing", [None, "positions", "protection", "fills"])
def test_interrupted_unprotected_fill_has_uncertain_recovery_receipt(size, missing):
    from tests.v4.platform.fixtures.synthetic_accounting import interrupted_recovery, restart_pages

    run = execute(size)
    pages = [page for page in restart_pages(run) if page["stream"] != missing]
    replayed, receipt = interrupted_recovery(run, pages)
    assert replayed["readiness"] == "STOPPED" and replayed["uncertain"]
    # PF6.3 gives the partial-fill protection obligation precedence over
    # the missing page. It must still report the gap, not attest retention.
    partial = size == "1.000000"
    assert replayed["outcome"] == (
        "STOPPED_UNPROTECTED" if missing is None or partial else "STOPPED_RECONCILE_REQUIRED"
    )
    assert replayed["protection_required"] is partial
    assert not replayed["protective_orders_retained"]
    assert ("reconciliation_incomplete" in replayed["reasons"]) is (missing is not None)
    assert ("protection_unknown" in replayed["reasons"]) is (missing is not None)
    for flag in ("runtime_effect", "venue_mutation", "auto_resume",
                 "redispatch_allowed", "auto_cancel_allowed", "converged"):
        assert replayed[flag] is False
    assert replayed["observed_dispatch_attempts"] == 0
    assert receipt["episode_id"] == run.summary_sha256
    assert receipt["operation_id"] == run.orders[0]["client_order_id"]
    assert receipt["correlation_id"] == run.executions[0].native_event_id
    assert receipt["outcome"] == {"type": "UNCERTAIN", "known": False}
    assert receipt["verification"]["state"] == "unknown"
    assert receipt["reason"] == replayed["outcome"]
    assert interrupted_recovery(run, pages) == (replayed, receipt)


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("complete", [True, False])
def test_interruption_binds_recovery_episode_to_receipt(monkeypatch, size, complete):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    run = execute(size)
    record, = run.executions
    pages = fixture.restart_pages(run)
    captured = []
    evaluate = fixture.evaluate_recovery_episode

    def capture(episode):
        decision = evaluate(episode)
        captured.append((episode, decision))
        return decision

    monkeypatch.setattr(fixture, "evaluate_recovery_episode", capture)
    replayed, receipt = fixture.interrupted_recovery(run, pages if complete else pages[:-1])
    assert len(captured) == 1
    (episode, decision), = captured
    assert episode["episode_id"] == receipt["episode_id"] == run.summary_sha256
    assert episode["operation_id"] == receipt["operation_id"] == record.client_order_id
    assert episode["account_uid"] == record.account_id
    assert episode["strategy_id"] == fixture.OWNER and episode["account_mode"] == "NETTING"
    assert episode["intent"]["id"] == receipt["correlation_id"] == record.native_event_id
    assert episode["idempotency"]["key"] == receipt["idempotency_key"]
    assert episode["postconditions"]["required"] == ["fresh_reconciliation"]
    assert episode["postconditions"]["satisfied"] is complete
    assert episode["action"] == "reconcile_only" and not episode["policy"]["scope_approved"]
    assert episode["outcome"] == receipt["outcome"] == {"type": "UNCERTAIN", "known": False}
    assert decision["outcome"] == "uncertain" and decision["observe_only"] is True
    assert set(decision["reasons"]) == (
        {"uncertain_outcome"} if complete else {"uncertain_outcome", "postconditions_incomplete"}
    )
    assert all(decision[k] is False for k in ("dispatch_allowed", "venue_mutation", "restart_safe", "terminal"))
    assert replayed["readiness"] == "STOPPED"


@pytest.mark.parametrize("fault", ["stale_cas", "lost_intent", "lease_drift", "wrong_action", "duplicate"])
def test_interruption_does_not_hide_invalid_episode_as_ordinary_uncertainty(native, monkeypatch, fault):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    pages = fixture.restart_pages(native)
    evaluate = fixture.evaluate_recovery_episode

    def corrupt(episode):
        if fault == "stale_cas":
            episode["observed_version"] += 1
        elif fault == "lost_intent":
            episode["intent"]["persisted"] = False
        elif fault == "lease_drift":
            episode["lease"]["generation"] += 1
        elif fault == "wrong_action":
            episode["action"] = "exchange_mutation"
        else:
            episode["idempotency"]["duplicate_conflict"] = True
        return evaluate(episode)

    monkeypatch.setattr(fixture, "evaluate_recovery_episode", corrupt)
    with pytest.raises(ValueError, match="unsafe interrupted recovery episode"):
        fixture.interrupted_recovery(native, pages)


def test_interruption_import_is_scoped(native, monkeypatch):
    import runpy
    import sys

    import nui.manager as parent
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    marker = object()
    monkeypatch.setattr(parent, "recovery_ops", marker, raising=False)
    monkeypatch.delitem(sys.modules, "nui.manager.recovery_ops", raising=False)
    isolated = runpy.run_path(fixture.__file__)
    assert parent.recovery_ops is marker and "nui.manager.recovery_ops" not in sys.modules
    isolated["interrupted_recovery"](native, isolated["restart_pages"](native))
    assert parent.recovery_ops is marker
    assert "nui.manager.recovery_ops" not in sys.modules


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("complete", [True, False])
def test_interruption_replay_uses_the_native_operation_and_capture(monkeypatch, size, complete):
    from unittest.mock import Mock

    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    run = execute(size)
    evaluate = Mock(wraps=fixture.evaluate_recovery_replay)
    monkeypatch.setattr(fixture, "evaluate_recovery_replay", evaluate)
    pages = fixture.restart_pages(run)
    result, receipt = fixture.interrupted_recovery(run, pages if complete else pages[:-1])
    evaluate.assert_called_once()
    replay, = evaluate.call_args.args
    assert replay["config_identity"] == run.summary_sha256
    assert replay["account_uid"] == run.native_accounting[0]["account_id"]
    assert replay["account_mode"] == "NETTING" and replay["strategy_id"] == fixture.OWNER
    assert replay["desired_state"] == "STOPPED"
    events = replay["events"]
    assert [e["type"] for e in events] == ["FILL", "PROCESS_RESTART", "RECONCILIATION"]
    assert events[0]["fill_state"] == ("FULL" if size == "0.250000" else "PARTIAL")
    assert events[2]["complete"] is complete
    assert events[2]["command_state"] == (run.orders[0]["order_status"] if complete else "UNKNOWN")
    assert events[2]["protection_state"] == ("ABSENT" if complete else "UNKNOWN")
    assert events[2]["owner_state"] == "KNOWN"
    # A terminal IOC remainder is not proof that a local cancel was sent.
    assert ("cancel_fill_goal_unverified" in result["reasons"]) is (complete and size == "1.000000")
    assert "cancel_fill_race" not in result["reasons"]
    assert result["runtime_effect"] is result["auto_cancel_allowed"] is False
    for n, event in enumerate(events, 1):
        assert event["sequence"] == n and event["operation_id"] == run.orders[0]["client_order_id"]
        assert event["event_id"] == f"{run.executions[0].native_event_id}:{n}"
    # The replay remains evidence, not a new recovery operation.
    intent = ["INTERRUPTED_RECOVERY", run.summary_sha256, run.executions[0].fingerprint]
    assert receipt["idempotency_key"] == sha256(canonical_json_bytes(["idempotency_key", *intent])).hexdigest()
    assert receipt["reason"] == result["outcome"]


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
def test_interruption_identity_survives_missing_and_restored_evidence(size):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    run = execute(size)
    pages = fixture.restart_pages(run)
    checks = [fixture.interrupted_recovery(run, cut) for cut in (pages, pages[:-1], [], pages)]
    assert checks[0] == checks[-1]
    assert "reconciliation_incomplete" not in checks[0][0]["reasons"]
    assert "reconciliation_incomplete" in checks[1][0]["reasons"]
    for field in ("episode_id", "operation_id", "correlation_id", "idempotency_key"):
        assert len({receipt[field] for _, receipt in checks}) == 1
    for replayed, receipt in checks:
        assert replayed["readiness"] == "STOPPED" and not replayed["redispatch_allowed"]
        assert not replayed["venue_mutation"] and not replayed["runtime_effect"]
        assert receipt["outcome"] == {"type": "UNCERTAIN", "known": False}
        assert receipt["reason"] == replayed["outcome"]

    # A command or an independent native capture must not alias the interruption.
    key = checks[0][1]["idempotency_key"]
    assert fixture.lifecycle_observation(run, pages, pending=False)[2]["idempotency_key"] != key
    other = execute(size)
    assert run.summary_sha256 == other.summary_sha256
    assert fixture.interrupted_recovery(other, fixture.restart_pages(other))[1]["idempotency_key"] != key


@pytest.mark.parametrize("leg", ["LONG", "SHORT"])
def test_native_hedging_filled_reduction_does_not_protect_either_leg(leg):
    from tests.v4.platform.fixtures.synthetic_hedging import hedged_run
    from tests.v4.platform.test_restart_state import reconciler

    run, events, _ = hedged_run(leg)
    assert len(events) == 3 and events[-1].protection_state == "MANAGED"
    assert all(order["order_status"] == "FILLED" for order in run.orders)
    positions = [{"native_id": p["position_id"], "status": "OPEN"} for p in run.positions]
    coverage = reconciler.evaluate_native_protection_coverage(
        native_positions=positions, native_protection=[],
        reconciliation_complete=True, generation=run.summary_sha256,
    )
    assert not coverage["all_legs_qualified"]
    assert not coverage["venue_mutation"]
    assert set(coverage["missing_position_ids"]) == {p["native_id"] for p in positions}


@pytest.mark.parametrize("invalid_leg", ["", "NET", "long", "SHORT ", False])
def test_native_hedging_rejects_ambiguous_target(invalid_leg):
    from tests.v4.platform.fixtures.synthetic_hedging import hedged_run

    with pytest.raises(ValueError, match="leg"):
        hedged_run(invalid_leg)


@pytest.mark.parametrize("change", [
    "missing_quote", "missing_bar", "duplicate", "swap_data", "swap_streams",
    "reordered", "wrong_instrument", "wrong_id", "wrong_sequence", "late_quote",
    "shifted", "changed_price", "dependency", "source", "requirements", "provider",
    "inactive", "association", "warmup", "settlement", "stale", "digest", "metadata",
])
def test_input_admission_denies_before_native_invocation(monkeypatch, change):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    inputs, evidence = fixture.feed_case()
    quote, bar = inputs
    source = fixture.native
    instrument = source.synthetic_instrument()
    end = 300_000_000_000
    if change == "missing_quote":
        inputs = (bar,)
    elif change == "missing_bar":
        inputs = (quote,)
    elif change == "duplicate":
        inputs += (bar,)
    elif change == "swap_data":
        inputs = (replace(quote, data=bar.data), replace(bar, data=quote.data))
    elif change == "swap_streams":
        inputs = (replace(quote, stream_id=bar.stream_id), replace(bar, stream_id=quote.stream_id))
    elif change == "reordered":
        inputs = (bar, quote)
    elif change == "wrong_instrument":
        other = source.synthetic_instrument("OMEGAUSD", "OMEGA")
        inputs = (replace(quote, data=source.synthetic_quote(other, ts_ns=end)), bar)
    elif change == "wrong_id":
        inputs = (replace(quote, instrument_id="OMEGAUSD.XEUR"), bar)
    elif change == "wrong_sequence":
        inputs = (replace(quote, source_sequence=9), bar)
    elif change == "late_quote":
        inputs = (replace(quote, data=source.synthetic_quote(instrument, ts_ns=end + 1)), bar)
    elif change in {"shifted", "changed_price"}:
        _, changed = source.synthetic_bar(
            instrument, ts_ns=end + int(change == "shifted"),
            close="99.00" if change == "changed_price" else "100.00",
        )
        inputs = (quote, replace(bar, data=changed))
    elif change in {"inactive", "association"}:
        left, right = evidence.subscriptions
        subscriptions = (
            (replace(left, active=False), right) if change == "inactive" else
            (replace(left, stream_id=right.stream_id), replace(right, stream_id=left.stream_id))
        )
        evidence = replace(evidence, subscriptions=subscriptions)
    elif change in {"warmup", "settlement", "stale"}:
        alteration = {
            "warmup": {"warmup_observations": 2},
            "settlement": {"settled_through_ns": end - 1},
            "stale": {"age_ns": 600_000_000_001},
        }[change]
        left, right = evidence.streams
        evidence = replace(evidence, streams=(replace(left, **alteration), right))
    else:
        evidence = replace(evidence, **{
            "dependency": {"dependency_ids": ("other",)},
            "source": {"source_binding_id": "other"},
            "requirements": {"data_requirements_id": "other"},
            "provider": {"provider_adapter_id": "other"},
            "digest": {"catalog_sha256": "1" * 64},
            "metadata": {"metadata_sha256": "1" * 64},
        }[change])

    def forbidden(*args, **kwargs):
        pytest.fail("unqualified input reached native execution")

    monkeypatch.setattr(source, "_run", forbidden)
    with pytest.raises(ValueError, match="input admission"):
        fixture.execute_ready("0.250000", inputs, evidence)


@pytest.mark.parametrize("field", [
    "bid_price", "ask_price", "bid_size", "ask_size",
    "open", "high", "low", "close", "volume",
    "price_increment", "size_increment", "min_quantity",
    "base_currency", "quote_currency",
])
def test_input_admission_rejects_hidden_fixed_point_drift(monkeypatch, field):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    inputs, evidence = fixture.feed_case()
    quote, bar = inputs
    instrument = fixture.native.synthetic_instrument()
    if hasattr(quote.data, field):
        original = quote.data
        keys = "instrument_id bid_price ask_price bid_size ask_size ts_event ts_init"
    elif hasattr(bar.data, field):
        original = bar.data
        keys = "bar_type open high low close volume ts_event ts_init"
    else:
        original = instrument
        keys = (
            "raw_symbol base_currency quote_currency price_precision size_precision "
            "price_increment size_increment min_quantity margin_init margin_maint maker_fee taker_fee "
            "ts_event ts_init"
        )
    kwargs = {key: getattr(original, key) for key in keys.split()}
    if original is instrument:
        kwargs["instrument_id"] = instrument.id
    value = kwargs[field]
    if field in {"base_currency", "quote_currency"}:
        kwargs[field] = type(value)(
            value.code, value.precision + 1, value.iso4217, value.name, value.currency_type,
        )
    else:
        kwargs[field] = type(value).from_raw(value.raw + 1, value.precision)
    altered = type(original)(**kwargs)
    if field in {"base_currency", "quote_currency"}:
        assert getattr(altered, field).precision != value.precision
    else:
        assert getattr(altered, field).raw != value.raw
    assert type(original).to_dict(original) == type(altered).to_dict(altered)
    if original is instrument:
        monkeypatch.setattr(fixture.native, "synthetic_instrument", lambda: altered)
    elif original is quote.data:
        inputs = (replace(quote, data=altered), bar)
    else:
        inputs = (quote, replace(bar, data=altered))

    def forbidden(*args, **kwargs):
        pytest.fail("raw drift reached native execution")

    monkeypatch.setattr(fixture.native, "_run", forbidden)
    with pytest.raises(ValueError, match="input admission"):
        fixture.execute_ready("0.250000", inputs, evidence)


@pytest.mark.parametrize("fault", [
    "stale", "unvalued", "generation", "missing", "duplicate", "wrong_mark",
    "unknown", "net", "other_fill", "unapproved_price",
])
def test_marked_wallet_rejects_detached_export(native, fault):
    from decimal import Decimal

    from nui.sdk.api_contract import projection_to_export_rows
    from tests.v4.platform.fixtures.synthetic_accounting import marked_wallet

    run = execute("1.000000") if fault == "other_fill" else native
    rows = projection_to_export_rows(project(
        replay(run), mark_age=30_001 if fault == "stale" else 0, conversion=fault != "unvalued",
    ))
    net, = (r for r in rows if r["metric"] == "net_pnl")
    if fault == "stale":
        assert net["metric_state"] == "STALE" and net["value"] is None
    elif fault == "unvalued":
        assert net["metric_state"] == "UNKNOWN" and net["value"] is None
    elif fault == "generation":
        net["source_generation"] = "f" * 64
    elif fault == "missing":
        rows.remove(net)
    elif fault == "duplicate":
        rows.append(dict(net))
    elif fault == "unknown":
        net["metric_state"] = "UNKNOWN"
    elif fault == "net":
        net["value"] = "0.2245"
    price = {"wrong_mark": Decimal(100), "unapproved_price": Decimal(102)}.get(fault, Decimal(101))
    if fault == "unapproved_price":
        rows = projection_to_export_rows(project(replay(run), mark_price=price))
    with pytest.raises(ValueError, match="marked wallet"):
        marked_wallet(native, rows, mark_price=price)


def test_marked_wallet_checks_native_total_even_when_exports_agree(native, monkeypatch):
    from decimal import Decimal

    from nui.sdk.api_contract import projection_to_export_rows
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    def wrong(*args, **kwargs):
        envelope = project(*args, **kwargs)
        envelope["payload"]["metrics"]["net_pnl"]["value"] = "0.22"
        return envelope

    monkeypatch.setattr(fixture, "project", wrong)
    rows = projection_to_export_rows(wrong(replay(native)))
    with pytest.raises(ValueError, match="marked wallet balance"):
        fixture.marked_wallet(native, rows, mark_price=Decimal(101))


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
def test_lifecycle_observation_rejects_execution_side_drift(size):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    run = execute(size)
    pages = fixture.restart_pages(run)
    other = replace(run.executions[0], position_side="SHORT")
    assert run.positions[0]["side"] == "LONG"
    with pytest.raises(ValueError, match="side"):
        fixture.lifecycle_observation(replace(run, executions=(other,)), pages, pending=False)


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("fault,expected", [
    ("lost", "DENY_DELIVERY_UNVERIFIED"),
    ("unacknowledged", "DENY_ACKNOWLEDGEMENT_REQUIRED"),
    ("missing_escalation", "DENY_ESCALATION_REQUIRED"),
    ("remediate", "DENY_UNSAFE_AUTO_REMEDIATION"),
    ("missing_page", "VERIFIED"),
    ("substituted", "VERIFIED"),
    ("pending", "VERIFIED"),
])
def test_incident_hold_separates_delivery_from_admission(size, fault, expected):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    run = execute(size)
    pages = fixture.restart_pages(run)
    alert = fixture.incident_alert(run)
    if fault == "lost":
        alert["delivery_attempts"][0]["result"] = "failed"
    elif fault == "unacknowledged":
        alert["acknowledgement"]["status"] = "pending"
    elif fault == "missing_escalation":
        alert["escalation"] = []
    elif fault == "remediate":
        alert["handler_auto_remediation"] = True
    elif fault == "missing_page":
        pages.pop()
    elif fault == "substituted":
        pages[-1]["records"] = [{"identity": "fake-stop", "status": "ACTIVE"}]
    original = canonical_json_bytes([pages, alert])
    observation, restart, supervisor, delivery = fixture.incident_hold(
        run, pages, alert, pending=fault == "pending", risk_stop=False,
    )
    assert canonical_json_bytes([pages, alert]) == original
    assert delivery["outcome"] == expected
    assert delivery["activation_allowed"] is (expected == "VERIFIED")
    assert delivery["auto_remediation"] is delivery["venue_mutation"] is False
    assert observation["complete"] is (fault not in {"pending", "missing_page", "substituted"})
    assert restart["entry_ready"] is False and "dispatch" not in restart
    assert supervisor["outcome"] == supervisor["entry_admission"] == "DENY"
    assert supervisor["desired_state"] == "REDUCING"
    assert supervisor["exit_and_protection"] == "CONTINUE_MANAGED"
    assert "dispatch" not in supervisor and supervisor["venue_mutation"] is False


@pytest.mark.parametrize("fault", ["other_fill", "clock", "severity", "pending", "risk_stop"])
def test_incident_hold_requires_independent_incident_binding(native, fault):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    alert = fixture.incident_alert(native)
    if fault == "other_fill":
        alert["alert_id"] = fixture.incident_alert(execute("1.000000"))["alert_id"]
        assert alert["alert_id"] != fixture.incident_alert(native)["alert_id"]
    elif fault == "clock":
        alert["raised_at_ms"] -= 1
    elif fault == "severity":
        alert["severity"] = "high"
    reason = "explicit" if fault in {"risk_stop", "pending"} else "alert does not identify"
    with pytest.raises(ValueError, match=reason):
        fixture.incident_hold(
            native, fixture.restart_pages(native), alert,
            pending=0 if fault == "pending" else False,
            risk_stop=0 if fault == "risk_stop" else False,
        )


@pytest.mark.parametrize("drift", ["receipt_id", "channel", "recipient"])
def test_incident_hold_cannot_substitute_another_delivery(native, drift):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    alert = fixture.incident_alert(native)
    if drift == "receipt_id":
        other = fixture.incident_alert(execute("1.000000"))
        alert["delivery_attempts"] = other["delivery_attempts"]
    elif drift == "channel":
        alert["delivery_attempts"][0]["channel"] = "different-channel"
    else:
        alert["escalation"][0]["recipient"] = "different-recipient"
    with pytest.raises(ValueError, match="delivery route"):
        fixture.incident_hold(native, fixture.restart_pages(native), alert, pending=False, risk_stop=False)


@pytest.mark.parametrize("size,cash", [("0.250000", "374.99 USD"), ("1.000000", "349.99 USD")])
@pytest.mark.parametrize("quoted", [False, True])
def test_simulated_cost_cannot_be_replaced_with_matching_wallet(size, cash, quoted):
    run = execute(size, quoted=quoted)
    summary = load_json_strict(run.summary_bytes)
    account, = summary["native_accounting"]
    summary["fills"][0]["commission"] = "0.01 USD"
    account["commissions"][0]["money"] = "0.01 USD"
    summary["positions"][0]["realized_pnl"] = "-0.01 USD"
    wallet = next(row for row in account["balances"] if row["currency"] == "USD")
    wallet.update(total=cash, free=cash)
    with pytest.raises(ValueError, match="fee evidence mismatch"):
        replay(_recapture(run, summary, run.executions[0]))


@pytest.mark.parametrize("quoted", [False, True])
@pytest.mark.parametrize("change", [
    "schema", "extra", "actor", "strategy", "keys", "empty", "late_init",
    "wrong_time", "event_count", "wrong_profile_count", "replaced_actor", "replaced_strategy",
    "partial_wrong_count",
])
def test_capture_boundary_rejects_rehashed_contradictions(quoted, change):
    run = execute("1.000000" if change == "partial_wrong_count" else "0.250000", quoted=quoted)
    summary = load_json_strict(run.summary_bytes)
    event, = run.executions
    if change == "schema":
        summary["schema_version"] = "unsupported"
    elif change == "extra":
        summary["unknown"] = None
    elif change == "actor":
        summary["actor_projection"] = {}
    elif change == "strategy":
        summary["strategy_local_accounting"] = {"net": "1"}
    elif change == "replaced_actor":
        summary["actor_projection"]["status_after_submit"] = "DENIED"
        run = replace(run, actor_projection=summary["actor_projection"])
    elif change == "replaced_strategy":
        summary["strategy_local_accounting"] = {"net": "1"}
        run = replace(run, strategy_local_accounting=summary["strategy_local_accounting"])
    elif change == "keys":
        summary["input_total_order_keys"][0][1] = "7"
    elif change == "empty":
        summary["input_total_order_keys"] = []
        run = replace(run, input_order_keys=())
    elif change == "late_init":
        summary["orders"][0]["ts_init_ns"] = "300000000001"
    elif change == "wrong_time":
        shifted = "300001000000"
        summary["orders"][0]["ts_last_ns"] = shifted
        summary["fills"][0]["ts_event_ns"] = shifted
        summary["positions"][0]["ts_opened_ns"] = shifted
        event = replace(event, ts_event_ns=int(shifted))
    elif change == "partial_wrong_count":
        summary["native_accounting"][0]["event_count"] = 2
    else:
        summary["native_accounting"][0]["event_count"] = 0 if change == "event_count" else 3
    with pytest.raises(ValueError, match="capture boundary"):
        replay(_recapture(run, summary, event))


@pytest.mark.parametrize("case", ["actor", "strategy", "actor_pairs", "empty_pairs", "digest"])
def test_capture_boundary_rejects_detached_result_fields(native, case):
    if case == "actor":
        run = replace(native, actor_projection={})
    elif case == "strategy":
        run = replace(native, strategy_local_accounting={"net": "1"})
    elif case == "actor_pairs":
        pairs = [("status_after_submit", "DENIED"), *native.actor_projection.items()]
        run = replace(native, actor_projection=pairs)
    elif case == "empty_pairs":
        run = replace(native, strategy_local_accounting=[])
    else:
        # Constructor checks the digest. Replay must also reject a detached copy.
        run = replace(native)
        object.__setattr__(run, "summary_sha256", "0" * 64)
    with pytest.raises(ValueError, match="capture boundary"):
        replay(run)


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("drift", [
    "float", "bool", "buyer", "timestamp", "whole",
    "missing", "duplicate", "source", "fee", "rehashed", "attribution", "owner_amount",
    "rounding", "balances", "quantity", "trade", "generation", "watermark", "position", "pool_cost",
])
def test_export_requires_one_journal_cut(size, drift, monkeypatch):
    from decimal import Decimal

    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    journal = replay(execute(size))
    changes = {}
    if drift == "whole":
        other = replay(execute("1.000000" if size == "0.250000" else "0.250000"))
        journal = replace(other, capture=journal.capture, generation=journal.generation)
    elif drift == "float":
        changes["quantity"] = float(journal.quantity)
    elif drift == "bool":
        changes["balances"] = {key: amount or False for key, amount in journal.balances.items()}
    elif drift == "buyer":
        changes["trade"] = replace(journal.trade, is_buyer=1)
    elif drift == "timestamp":
        changes["fee"] = replace(journal.fee, event_time_ms=float(journal.fee.event_time_ms))
    elif drift == "missing":
        changes["events"] = ()
    elif drift == "duplicate":
        changes["events"] = (*journal.events, journal.fee)
    elif drift == "source":
        changes["fee"] = replace(journal.fee, source_payload_hash="f" * 64)
    elif drift in ("fee", "rehashed"):
        amount = Decimal("99")
        posting = replace(journal.fee.postings[0], amount=amount)
        fee = replace(journal.fee, amount=amount, postings=(posting,))
        changes["fee"] = fee
        if drift == "rehashed":
            events = tuple(fee if e == journal.fee else e for e in journal.events)
            changes.update(
                events=events,
                watermark=fixture._hash([e.content_hash for e in (*events, journal.attribution)]),
            )
    elif drift == "attribution":
        changes[drift] = replace(journal.attribution, reclassifies_identity="other")
    elif drift == "balances":
        changes[drift] = {}
    elif drift == "trade":
        changes[drift] = replace(journal.trade, raw_payload_hash="0" * 64)
    elif drift in ("generation", "watermark"):
        changes[drift] = "0" * 64
    elif drift == "position":
        changes[drift] = {**journal.position, "side": "SHORT"}
    else:
        changes[drift] = Decimal("99")

    def unexpected(*args, **kwargs):
        pytest.fail("detached journal reached calculator")

    monkeypatch.setattr(fixture.pnl, "calculate", unexpected)
    with pytest.raises(ValueError, match="journal cut"):
        project(replace(journal, **changes))


@pytest.mark.parametrize("fault", [
    "missing", "repeated", "other_leg", "other_run", "unowned", "duplicate_trade",
    "fee", "position_side", "wallet_fee", "wallet_total", "detached", "bypassed",
    "leg_instrument", "side_swap", "swapped_costs", "digest",
])
def test_hedge_fee_rejects_unproven_charge(fault):
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    run, executions, native = hedge.hedged_run("SHORT")
    if fault == "missing":
        executions = executions[:-1]
    elif fault == "repeated":
        executions = (*executions[:2], executions[1])
    elif fault == "other_leg":
        executions = (*executions[:2], replace(executions[2], position_id=executions[0].position_id))
    elif fault == "other_run":
        _, executions, _ = hedge.hedged_run("SHORT")
    elif fault == "unowned":
        executions = (*executions[:2], replace(executions[2], strategy_id="other"))
    elif fault == "bypassed":
        native = replace(native, bypassed=True)
    elif fault == "digest":
        # Simulate post-construction drift of a previously valid capture.
        object.__setattr__(run, "summary_sha256", "1" * 64)
    else:
        summary = load_json_strict(run.summary_bytes)
        wallet = summary["native_accounting"][0]
        if fault == "duplicate_trade":
            summary["fills"][2]["trade_id"] = summary["fills"][0]["trade_id"]
        elif fault == "fee":
            summary["fills"][2]["commission"] = "0.01000000 USDT"
        elif fault == "position_side":
            summary["positions"][1]["side"] = "LONG"
        elif fault == "leg_instrument":
            summary["positions"][0]["instrument_id"] = "OTHER.XEUR"
        elif fault in ("side_swap", "swapped_costs"):
            a, b = summary["positions"]
            key = "side" if fault == "side_swap" else "realized_pnl"
            a[key], b[key] = b[key], a[key]
        elif fault == "wallet_fee":
            wallet["commissions"][0]["money"] = "0.20000000 USDT"
        elif fault == "wallet_total":
            wallet["balances"][0]["total"] = "399.80000000 USDT"
        else:
            summary["fills"].pop()
        data = canonical_json_bytes(summary)
        run = replace(run, summary_bytes=data, summary_sha256=sha256(data).hexdigest(),
                      positions=tuple(summary["positions"]), native_accounting=tuple(summary["native_accounting"]),
                      fills=run.fills if fault == "detached" else tuple(summary["fills"]))
    with pytest.raises(ValueError, match="hedge fee"):
        hedge.hedge_fee_journal(run, executions, native)


def test_hedge_fee_duplicate_trade_even_when_sources_agree(monkeypatch):
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    run, events, capture = hedge.hedged_run("SHORT")
    order = capture.orders[-1]
    original = hedge._fill
    # Change only the trade ID on the reducing fill, in all three sources.
    duplicate_id = run.fills[0]["trade_id"]
    raw = hedge.OrderFilled.to_dict(original(order))
    raw["trade_id"] = duplicate_id
    duplicate = hedge.OrderFilled.from_dict(raw)
    monkeypatch.setattr(hedge, "_fill", lambda o: duplicate if o is order else original(o))
    event = hedge.from_native_event(duplicate, strategy_id=events[-1].strategy_id, order=order)
    summary = load_json_strict(run.summary_bytes)
    summary["fills"][-1]["trade_id"] = duplicate_id
    data = canonical_json_bytes(summary)
    altered = replace(run, summary_bytes=data, summary_sha256=sha256(data).hexdigest(),
                      fills=tuple(summary["fills"]))
    with pytest.raises(ValueError, match="hedge fee does not match native trade"):
        hedge.hedge_fee_journal(altered, (*events[:-1], event), capture)


@pytest.mark.parametrize("protect", [(), ("LONG",), ("SHORT",), ("SHORT", "LONG")])
@pytest.mark.parametrize("complete", [False, True])
def test_native_resting_stops_only_qualify_observed_legs(protect, complete):
    from tests.v4.platform.fixtures.synthetic_hedging import hedged_run
    from tests.v4.platform.test_restart_state import reconciler

    run, _, capture = hedged_run(None, protect=protect)
    evidence = capture.stop_inventory(run)
    legs = {p["side"]: p["position_id"] for p in run.positions}
    assert len(legs) == len(evidence["native_positions"]) == 2
    assert len(evidence["native_protection"]) == len(protect)
    actual = {s["position_native_id"] for s in evidence["native_protection"]}
    assert actual == {legs[side] for side in protect}
    coverage = reconciler.evaluate_native_protection_coverage(
        **evidence, reconciliation_complete=complete, generation=run.summary_sha256,
    )
    assert coverage["all_legs_qualified"] is (complete and len(protect) == 2)
    assert not coverage["venue_mutation"]
    if complete:
        assert set(coverage["missing_position_ids"]) == set(legs.values()) - actual
    else:
        assert not coverage["qualified_position_ids"]
    if protect:
        evidence["native_protection"].append(evidence["native_protection"][0].copy())
        invalid = reconciler.evaluate_native_protection_coverage(
            **evidence, reconciliation_complete=True, generation=run.summary_sha256,
        )
        assert not invalid["all_legs_qualified"] and not invalid["venue_mutation"]


@pytest.mark.parametrize("legs", [("LONG", "SHORT"), ("SHORT", "LONG"), ("SHORT",), ("LONG",)])
def test_native_resting_stops_bind_cache_links_into_summary(legs):
    from tests.v4.platform.fixtures.synthetic_hedging import hedged_run

    run, _, capture = hedged_run(None, protect=legs)
    summary = load_json_strict(run.summary_bytes)
    assert sha256(run.summary_bytes).hexdigest() == run.summary_sha256
    assert summary["actor_projection"]["stop_links"] == [
        {
            "client_order_id": str(order.client_order_id),
            "position_id": str(position.id),
            "reduce_only": True,
            "trigger_price": str(order.trigger_price),
        }
        for order, position in capture.resting
    ]
    assert len(capture.resting) == len(legs)


@pytest.mark.parametrize("change", ["wrong_link", "unbound", "missing", "other_run", "bypass", "not_stop"])
def test_native_resting_stops_reject_detached_evidence(change):
    from tests.v4.platform.fixtures.synthetic_hedging import hedged_run

    run, _, capture = hedged_run(None, protect=("LONG", "SHORT"))
    first, second = capture.resting
    if change == "wrong_link":
        capture = replace(capture, resting=((first[0], second[1]), second))
    elif change == "unbound":
        capture = replace(capture, resting=((first[0], None), second))
    elif change == "missing":
        capture = replace(capture, resting=(first,))
    elif change == "other_run":
        run, _, _ = hedged_run(None, protect=("SHORT", "LONG"))
    elif change == "bypass":
        capture = replace(capture, bypassed=True)
    else:
        capture = replace(capture, resting=((capture.orders[0], first[1]), second))
    with pytest.raises(ValueError, match="stop"):
        capture.stop_inventory(run)


@pytest.mark.parametrize("change", [
    "missing_order", "extra_order", "canceled", "partial", "opposite", "venue",
    "leg_qty", "leg_side", "duplicate_leg", "changed_actor", "reduced_long",
    "reduced_short", "other_orders", "double_leg", "no_rows", "no_pos", "no_projection",
])
def test_native_resting_stops_require_one_matching_inventory(change):
    from tests.v4.platform.fixtures.synthetic_hedging import hedged_run

    run, _, capture = hedged_run(None, protect=("LONG", "SHORT"))
    summary = load_json_strict(run.summary_bytes)
    rows, legs = summary["orders"], summary["positions"]
    if change.startswith("reduced_"):
        _, _, reduced = hedged_run(change.split("_")[1].upper())
        capture = replace(capture, positions=reduced.positions)
    elif change == "other_orders":
        _, _, reduced = hedged_run("LONG")
        capture = replace(capture, orders=reduced.orders)
    elif change == "double_leg":
        capture = replace(capture, positions=capture.positions + capture.positions[:1])
    elif change == "no_rows":
        run = replace(run, orders=())
    elif change == "no_pos":
        run = replace(run, positions=())
    elif change == "no_projection":
        run = replace(run, actor_projection={})
    else:
        if change == "missing_order":
            rows.pop()
        elif change == "extra_order":
            rows.append(dict(rows[-1], client_order_id="extra"))
        elif change == "canceled":
            rows[-1]["order_status"] = "CANCELED"
        elif change == "partial":
            rows[-1]["filled_quantity"] = "0.200000"
        elif change == "opposite":
            rows[-1]["order_side"] = "SELL"
        elif change == "venue":
            rows[-1]["venue_order_id"] = "another"
        elif change == "leg_qty":
            legs[0]["quantity"] = "0.750000"
        elif change == "leg_side":
            legs[0]["side"] = legs[1]["side"]
        elif change == "duplicate_leg":
            legs.append(legs[0])
        else:
            summary["actor_projection"]["stop_links"][0]["reduce_only"] = 1
        payload = canonical_json_bytes(summary)
        assert payload != run.summary_bytes
        run = replace(
            run, orders=tuple(rows), positions=tuple(legs), actor_projection=summary["actor_projection"],
            summary_bytes=payload, summary_sha256=sha256(payload).hexdigest(),
        )
        denial = "detached stop links" if change == "changed_actor" else "detached stop inventory"
        with pytest.raises(ValueError, match=denial):
            replace(capture, generation=run.summary_sha256).stop_inventory(run)
    with pytest.raises(ValueError, match="stop"):
        capture.stop_inventory(run)


@pytest.mark.parametrize("protected", ["LONG", "SHORT"])
@pytest.mark.parametrize("omit", ["position", "opening", "repeat_position", "repeat_opening"])
def test_native_resting_stops_cannot_drop_the_other_exposure(protected, omit):
    from tests.v4.platform.fixtures.synthetic_hedging import hedged_run

    run, _, capture = hedged_run(None, protect=(protected,))
    summary = load_json_strict(run.summary_bytes)
    stop, kept = capture.resting[0]
    kept_id = str(kept.id)
    count = 2 if omit.startswith("repeat") else 1
    if omit.endswith("position"):
        summary["positions"] = [p for p in summary["positions"] if p["position_id"] == kept_id] * count
        capture = replace(capture, positions=(kept,) * count)
    else:
        opening, = [o for o in capture.orders if str(o.position_id) == kept_id]
        summary["orders"] = [o for o in summary["orders"] if o["position_id"] == kept_id] * count + [
            o for o in summary["orders"] if o["client_order_id"] == str(stop.client_order_id)
        ]
        summary["fills"] = [f for f in summary["fills"] if f["position_id"] == kept_id] * count
        capture = replace(capture, orders=(opening,) * count)
    payload = canonical_json_bytes(summary)
    assert payload != run.summary_bytes
    altered = replace(
        run, orders=tuple(summary["orders"]), positions=tuple(summary["positions"]),
        fills=tuple(summary["fills"]), summary_bytes=payload, summary_sha256=sha256(payload).hexdigest(),
    )
    with pytest.raises(ValueError, match="stop"):
        capture.stop_inventory(altered)


@pytest.mark.parametrize("protected", ["LONG", "SHORT"])
@pytest.mark.parametrize("change", ["hidden_stop", "short_leg", "repeat_stop"])
def test_native_resting_stops_cannot_hide_extra_orders_or_reductions(protected, change):
    from tests.v4.platform.fixtures.synthetic_hedging import hedged_run

    run, _, capture = hedged_run(None, protect=(protected,))
    summary = load_json_strict(run.summary_bytes)
    if change == "short_leg":
        opposite = "SHORT" if protected == "LONG" else "LONG"
        reduced, _, source = hedged_run(opposite)
        summary["positions"] = list(reduced.positions)
        capture = replace(capture, positions=tuple(
            pos if pos.side.name == protected else replacement
            for pos, replacement in zip(capture.positions, source.positions, strict=True)
        ))
    else:
        summary["orders"].append(summary["orders"][-1])
        if change == "hidden_stop":
            capture = replace(capture, orders=capture.orders + (capture.resting[0][0],))
        else:
            links = summary["actor_projection"]["stop_links"]
            links.append(links[0])
            capture = replace(capture, resting=capture.resting * 2)
    payload = canonical_json_bytes(summary)
    assert payload != run.summary_bytes
    altered = replace(
        run, orders=tuple(summary["orders"]), positions=tuple(summary["positions"]),
        actor_projection=summary["actor_projection"], summary_bytes=payload,
        summary_sha256=sha256(payload).hexdigest(),
    )
    with pytest.raises(ValueError, match="stop"):
        capture.stop_inventory(altered)
    # Even copying the altered digest cannot repair a contradictory cut.
    with pytest.raises(ValueError, match="stop"):
        replace(capture, generation=altered.summary_sha256).stop_inventory(altered)


def test_native_resting_stops_generation_alone_must_match():
    from tests.v4.platform.fixtures.synthetic_hedging import hedged_run

    run, _, capture = hedged_run(None, protect=("LONG", "SHORT"))
    other, _, _ = hedged_run(None, protect=("LONG",))
    assert other.summary_sha256 != capture.generation
    with pytest.raises(ValueError, match="stop generation"):
        replace(capture, generation=other.summary_sha256).stop_inventory(run)


@pytest.mark.parametrize("change", ["LONG", "SHORT", "missing"])
def test_native_resting_stops_require_unreduced_profile(change):
    from tests.v4.platform.fixtures.synthetic_hedging import hedged_run

    run, _, capture = hedged_run(None, protect=("LONG", "SHORT"))
    summary = load_json_strict(run.summary_bytes)
    projection = summary["actor_projection"]
    if change == "missing":
        del projection["reduce_leg"]
    else:
        projection["reduce_leg"] = change
    payload = canonical_json_bytes(summary)
    digest = sha256(payload).hexdigest()
    altered = replace(run, actor_projection=projection, summary_bytes=payload, summary_sha256=digest)
    with pytest.raises(ValueError, match="stop"):
        replace(capture, generation=digest).stop_inventory(altered)

@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
def test_cancel_ack_before_native_fill_is_not_convergence(monkeypatch, size):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    run = execute(size)
    evaluate = fixture.evaluate_recovery_replay
    histories = []

    def inject(context):
        events = context["events"]
        ack = dict(type="CANCEL_ACK", operation_id=events[0]["operation_id"],
                   sequence=1, event_id="synthetic-cancel-ack")
        late = [dict(event, sequence=i) for i, event in enumerate(events, 2)]
        histories.append([ack, *late])
        return evaluate({**context, "events": histories[-1]})

    monkeypatch.setattr(fixture, "evaluate_recovery_replay", inject)
    result, receipt = fixture.interrupted_recovery(run, fixture.restart_pages(run))
    history, = histories
    assert history[1]["type"] == "FILL"
    assert history[1]["operation_id"] == run.executions[0].client_order_id
    assert result["readiness"] == "STOPPED" and result["uncertain"]
    assert "cancel_fill_race" in result["reasons"]
    assert ("cancel_fill_goal_unverified" in result["reasons"]) is (size == "1.000000")
    assert not result["out_of_order"]
    for flag in ("runtime_effect", "venue_mutation", "converged", "auto_resume",
                 "auto_cancel_allowed", "redispatch_allowed"):
        assert result[flag] is False
    assert receipt["outcome"] == {"type": "UNCERTAIN", "known": False}

@pytest.mark.parametrize("fault", [
    "missing", "duplicate", "reordered", "extra", "list", "wrong_type",
    "stale", "inactive", "gap", "warmup", "instrument", "manifest", "command",
    "pin", "catalog", "metadata", "cycle", "hidden", "bool_time", "extra_key",
])
def test_minute_cut_denies_before_aggregation(monkeypatch, fault):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    bars, command = fixture.minute_case()
    observation = command["observation"]
    stream = observation["streams"][0]
    if fault == "missing":
        bars = bars[1:]
    elif fault == "duplicate":
        bars = (bars[0], *bars[:-1])
    elif fault == "reordered":
        bars = bars[::-1]
    elif fault == "extra":
        bars += bars[-1:]
    elif fault == "list":
        bars = list(bars)
    elif fault == "wrong_type":
        bars = (None, *bars[1:])
    elif fault == "stale":
        stream["age_ns"] += 1
    elif fault == "inactive":
        observation["subscriptions"][0]["active"] = False
    elif fault == "gap":
        stream["observed_open_ns"].pop()
    elif fault == "warmup":
        command["manifest"]["data"]["warmup_bars"] -= 1
    elif fault == "instrument":
        command["manifest"]["data"]["instrument"] = "OTHER"
    elif fault == "manifest":
        command["evidence"]["manifest_sha256"] = "e" * 64
    elif fault == "command":
        command["command_id"] = "another"
    elif fault == "pin":
        command["expected_request_sha256"] = "a" * 64
    elif fault == "catalog":
        observation["catalog_sha256"] = command["request"]["expected_catalog_sha256"] = "e" * 64
    elif fault == "metadata":
        observation["metadata_sha256"] = "e" * 64
    elif fault == "cycle":
        stream["observed_open_ns"][0] = command
    elif fault == "hidden":
        class Duplicate(dict):
            def items(self):
                return [*super().items(), *super().items()]

        command["observation"] = Duplicate(observation)
    elif fault == "bool_time":
        stream["observed_open_ns"][0] = False
    else:
        command["activation_allowed"] = True

    def unexpected(*args, **kwargs):
        pytest.fail("invalid minute cut reached aggregation or execution")

    monkeypatch.setattr(fixture, "BarBuilder", unexpected)
    monkeypatch.setattr(fixture.native, "_run", unexpected)
    with pytest.raises(ValueError, match="minute"):
        fixture.execute_minutes(bars, command)

@pytest.mark.parametrize("index", range(5))
@pytest.mark.parametrize("field", ["volume", "ts_init", "close"])
def test_minute_cut_detects_changed_bar_before_builder(monkeypatch, index, field):
    from nautilus_trader.model.data import Bar
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    bars, command = fixture.minute_case()
    payload = Bar.to_dict(bars[index])
    if field == "ts_init":
        payload[field] += 1
    elif field == "volume":
        payload[field] = "0.400001"
    else:
        payload[field] = "99.99"
    changed = bars[:index] + (Bar.from_dict(payload),) + bars[index + 1:]

    def unexpected(*args, **kwargs):
        pytest.fail("changed minute reached BarBuilder")

    monkeypatch.setattr(fixture, "BarBuilder", unexpected)
    with pytest.raises(ValueError, match="minute"):
        fixture.execute_minutes(changed, command)

@pytest.mark.parametrize("fault", [
    "actor_bytes", "constructor_bytes", "pin", "missing", "source_denied",
    "actor_digest", "source_tree", "strategy_import_path", "config_import_path",
    "entry_allowed", "target_interval",
])
def test_minute_cut_requires_independent_actor_evidence(monkeypatch, fault):
    from nui.sdk import supervisor_onboarding_contract as onboarding
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    bars, command = fixture.minute_case()
    assert {"identity", "materials", "expected_identity_sha256"} <= command.keys()
    if fault in ("actor_bytes", "constructor_bytes"):
        key = "executable_path" if fault == "actor_bytes" else "config_path"
        command["materials"][command["manifest"][key]] += b" "
    elif fault == "pin":
        command["expected_identity_sha256"] = "b" * 64
    elif fault == "missing":
        del command["materials"]
    elif fault in ("actor_digest", "source_tree", "strategy_import_path", "config_import_path"):
        # Change both copies together. Only the independent identity pin
        # distinguishes these well-formed variants from the intended actor.
        identity, files = fixture._minute_actor()
        if fault == "actor_digest":
            files[identity.strategy_path] += b" "
            identity = replace(identity, source_sha256=sha256(files[identity.strategy_path]).hexdigest())
        else:
            value = "f" * 40 if fault == "source_tree" else "synthetic:Other"
            identity = replace(identity, **{fault: value})
        monkeypatch.setattr(fixture, "_minute_actor", lambda: (identity, files.copy()))
        bars, command = fixture.minute_case()
    elif fault == "entry_allowed":
        validate = onboarding.evaluate_source_bound_onboarding_command

        def contradictory(*args, **kwargs):
            result = validate(*args, **kwargs)
            assert result["outcome"] == "ALLOW"
            return dict(result, entry_admission="ALLOW")

        monkeypatch.setattr(onboarding, "evaluate_source_bound_onboarding_command", contradictory)
    elif fault == "target_interval":
        (quote, target), evidence = fixture.feed_case()
        wrong = replace(target, data=bars[-1])
        monkeypatch.setattr(fixture, "feed_case", lambda: ((quote, wrong), evidence))
    else:
        # Keep the caller and reconstructed evidence identical. PF8 must
        # still independently reject drift before any bar reaches the actor.
        original = onboarding.evaluate_source_bound_onboarding_command

        def drift(*args, **kwargs):
            files = kwargs["materials"].copy()
            files[kwargs["manifest"]["executable_path"]] += b" "
            return original(*args, **dict(kwargs, materials=files))

        monkeypatch.setattr(onboarding, "evaluate_source_bound_onboarding_command", drift)

    def unexpected(*args, **kwargs):
        pytest.fail("unverified actor reached aggregation or execution")

    monkeypatch.setattr(fixture, "BarBuilder", unexpected)
    monkeypatch.setattr(fixture.native, "_run", unexpected)
    with pytest.raises(ValueError, match="minute"):
        fixture.execute_minutes(bars, command)


@pytest.mark.parametrize("fault", ["factory", "quantity", "quantity_alias", "instrument", "bar_type"])
def test_minute_cut_rejects_substituted_actor_before_native_run(monkeypatch, fault):
    from tests.v4.platform.fixtures import synthetic_accounting as fixture
    from tests.v4.platform.fixtures.synthetic_order_actor import SyntheticOrderActor

    bars, command = fixture.minute_case()
    original = SyntheticOrderActor.__init__

    def unexpected(*args, **kwargs):
        pytest.fail("unexpected actor construction or native run")

    def altered(actor, bar_type, target_instrument_id, quantity):
        original(actor, bar_type, target_instrument_id, quantity)
        if fault == "quantity":
            actor.quantity = "0.25"
        elif fault == "quantity_alias":
            class Alias(str):
                def __eq__(self, other):
                    return True

                def __ne__(self, other):
                    return False

            actor.quantity = Alias("1.000000")
        elif fault == "instrument":
            actor.target_instrument_id = fixture.native.synthetic_instrument("BETAUSD", "BETA").id
        else:
            actor.bar_type = bars[0].bar_type

    if fault == "factory":
        monkeypatch.setattr(fixture.native, "SyntheticOrderActor", unexpected)
    else:
        monkeypatch.setattr(SyntheticOrderActor, "__init__", altered)
    monkeypatch.setattr(fixture.native, "_run", unexpected)
    with pytest.raises(ValueError, match="actor"):
        fixture.execute_minutes(bars, command)


def test_minute_cut_rejects_coherently_recomputed_source(monkeypatch):
    from tests.v4.platform import test_onboarding
    from tests.v4.platform.fixtures import synthetic_accounting as fixture

    original = test_onboarding._minute_data

    def changed():
        command = original()
        for key in ("request", "observation"):
            command[key]["catalog_id"] = "different.closed"
        return command

    monkeypatch.setattr(test_onboarding, "_minute_data", changed)
    with pytest.raises(ValueError, match="minute"):
        fixture.execute_minutes(*fixture.minute_case())

@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("change", [{"ts_init_ns": 0}, {"protection_state": "MANAGED"}])
def test_native_execution_metadata_must_match_capture(size, change):
    run = execute(size)
    event, = run.executions
    assert event.ts_init_ns == event.ts_event_ns == 300_000_000_000
    assert event.protection_state == "NONE"
    altered = replace(run, executions=(replace(event, **change),))
    with pytest.raises(ValueError, match="execution record mismatch"):
        replay(altered)

@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
@pytest.mark.parametrize("extra", [
    {"tags": ["safety"]}, {"tags": ["hard_floor"]}, {"tags": []}, {"unexpected": "field"},
])
def test_fixed_ioc_payload_rejects_additions(size, extra):
    from nui.sdk.execution_events import ExecutionEvent

    run = execute(size)
    event, = run.executions
    row = event.canonical_record()
    assert "tags" not in row["payload"] and row["protection_state"] == "NONE"
    row["payload"] = {**row["payload"], **extra}
    altered = ExecutionEvent.from_mapping(row)
    assert altered.fingerprint != event.fingerprint
    with pytest.raises(ValueError, match="execution record mismatch"):
        replay(replace(run, executions=(altered,)))


@pytest.mark.parametrize("size", ["0.250000", "1.000000"])
def test_fixed_ioc_payload_cannot_infer_order_side_from_position(size):
    run = execute(size)
    event, = run.executions
    assert event.position_side is None and run.positions[0]["side"] == "LONG"
    inferred = replace(event, position_side=run.positions[0]["side"])
    assert inferred.fingerprint != event.fingerprint
    with pytest.raises(ValueError, match="side"):
        replay(replace(run, executions=(inferred,)))


@pytest.mark.parametrize("stream", ["orders", "fills", "positions", "protection"])
@pytest.mark.parametrize("fault", ["outside", "omitted", "changed"])
def test_hedge_account_never_filters_unpaired_reports(stream, fault):
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    run, _, capture = hedge.hedged_run(None, protect=("LONG", "SHORT"))
    expected = hedge.expected_hedge_reports()
    if fault == "outside":
        expected[stream].append(dict(
            identity="foreign", instrument_id="BETAUSDT-PERP.XEUR", report_sha256="a" * 64,
        ))
    elif fault == "omitted":
        expected[stream].pop()
    else:
        expected[stream][0]["report_sha256"] = "b" * 64
    check = capture.account_coverage(run, expected)
    assert "account_coverage_unproven" in check["reasons"]
    assert check["outcome"] == "unknown" and not check["account_coverage_complete"]
    assert check["streams"][stream]["pagination_complete"]
    assert check["records_by_stream"][stream] and check["observe_only"]


def test_hedge_account_native_success_cannot_clear_missing_cache():
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    run, _, capture = hedge.hedged_run(None, protect=("LONG", "SHORT"))
    uncached = replace(capture, cached_instruments=("BETAUSDT-PERP.XEUR",))
    check = uncached.account_coverage(run, hedge.expected_hedge_reports())
    assert check["outcome"] == "unknown" and not check["account_coverage_complete"]
    assert check["records_by_stream"]["positions"] and not check["reconciliation_complete"]


def test_hedge_account_rejects_detached_wallet_and_absent_account_report():
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    run, _, capture = hedge.hedged_run(None, protect=("LONG", "SHORT"))
    expected = hedge.expected_hedge_reports()
    wallet = dict(run.native_accounting[0], balances=[])
    with pytest.raises(ValueError, match="detached native account"):
        capture.account_coverage(replace(run, native_accounting=(wallet,)), expected)
    expected["account"].clear()
    check = capture.account_coverage(run, expected)
    assert check["outcome"] == "unknown" and not check["account_coverage_complete"]


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("change", ["opening", "linked", "both", "fill_only", "same_account"])
def test_hedge_account_binds_native_leg_events(index, change):
    from nautilus_trader.model.position import Position
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    run, _, capture = hedge.hedged_run(None, protect=("LONG", "SHORT"))
    target = "XEUR-001" if change == "same_account" else "XEUR-002"

    def reconstruct(order):
        result = type(order).create(order.events[0])
        for event in order.events[1:]:
            payload = type(event).to_dict(event)
            if change != "fill_only" or isinstance(event, hedge.OrderFilled):
                payload["account_id"] = target
            result.apply(type(event).from_dict(payload))
        assert str(result.account_id) == ("XEUR-001" if change == "fill_only" else target)
        return result

    orders, positions, stops = map(list, (capture.orders, capture.positions, capture.resting))
    opening = reconstruct(orders[index])
    if change != "linked":
        orders[index] = opening
    if change not in ("opening", "fill_only"):
        positions[index] = Position(capture.instrument, hedge._fill(opening))
        stops[index] = (reconstruct(stops[index][0]), positions[index])
    changed = replace(capture, orders=tuple(orders), positions=tuple(positions), resting=tuple(stops))
    expected = hedge.expected_hedge_reports()
    if change == "same_account":
        assert changed.account_coverage(run, expected)["account_coverage_complete"]
    else:
        with pytest.raises(ValueError, match="native account"):
            changed.account_coverage(run, expected)


@pytest.mark.parametrize("kind", [list, set, iter, dict.fromkeys])
def test_hedge_account_requires_immutable_cache(kind):
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    run, _, capture = hedge.hedged_run(None, protect=("LONG", "SHORT"))
    changed = replace(capture, cached_instruments=kind(capture.cached_instruments))
    with pytest.raises(ValueError, match="cache"):
        changed.account_coverage(run, hedge.expected_hedge_reports())


@pytest.mark.parametrize("fault", ["cache", "stop", "fee", "mark", "leg", "proposal", "collateral"])
def test_hedge_gross_rejects_detached_input(fault):
    from nui.sdk import pnl_calculator as pnl
    from tests.v4.platform.fixtures import synthetic_hedging as hedge

    run, events, capture = hedge.hedged_run(None, protect=("LONG", "SHORT"))
    if fault in ("cache", "stop", "fee"):
        if fault == "cache":
            capture = replace(capture, cached_instruments=())
        if fault == "stop":
            capture = replace(capture, resting=capture.resting[:1])
        if fault == "fee":
            events = events[:1]
        with pytest.raises(ValueError):
            hedge.hedge_gross_inputs(run, events, capture, "119.50")
        return

    cut, evidence = hedge.hedge_gross_inputs(run, events, capture, "119.50")
    if fault == "mark":
        positions = tuple(replace(p, mark_price=p.entry_price, valuation=replace(p.valuation, price=p.entry_price))
                          for p in cut.positions)
        cut = replace(cut, positions=positions)
    if fault == "leg":
        cut = replace(cut, positions=cut.positions[:1])
    if fault == "proposal":
        row, = evidence["pending"]
        evidence["pending"] = (replace(row, remaining=row.remaining / 2),)
    if fault == "collateral":
        evidence["collateral"] = replace(evidence["collateral"], ceiling=cut.capital.current_capital)
    with pytest.raises(ValueError, match="pin mismatch"):
        pnl.calculate_gross_exposure(cut, **evidence)


@pytest.mark.parametrize("change", [
    "trader", "strategy", "side", "reduce_only", "quote_quantity", "post_only",
    "time_in_force", "display_qty", "timestamp", "sub_ms", "price",
    "parent_order_id", "tags", "mutated", "hidden_quote", "denied", "mapping",
    "init_client", "init_price",
])
def test_native_proposal_rejects_unsupported_order(change):
    from nautilus_trader.core.uuid import UUID4
    from nautilus_trader.model.enums import OrderSide, TimeInForce
    from nautilus_trader.model.events import OrderDenied
    from nautilus_trader.model.identifiers import ClientOrderId, StrategyId, TraderId
    from nautilus_trader.model.objects import Quantity
    from tests.v4.platform.fixtures import synthetic_accounting as harness

    changes = {
        "trader": {"trader_id": TraderId("OTHER-001")},
        "strategy": {"strategy_id": StrategyId("OTHER-001")},
        "side": {"order_side": OrderSide.SELL},
        "time_in_force": {"time_in_force": TimeInForce.IOC},
        "display_qty": {"display_qty": Quantity.from_str("0.5")},
        "timestamp": {"ts_init": 18_000_000},
        "sub_ms": {"ts_init": 19_000_001},
        "price": {"price": "0"},
        "parent_order_id": {"parent_order_id": ClientOrderId("other")},
        "tags": {"tags": ["foreign"]},
        "hidden_quote": {"quote_quantity": True},
    }
    options = changes.get(change, {})
    if change in {"reduce_only", "quote_quantity", "post_only"}:
        options[change] = True
    order = harness.proposal_order(**options)
    if change == "init_client":
        order.init_event.set_client_order_id(ClientOrderId("foreign"))
    if change == "init_price":
        order.init_event.options["price"] = "0"
    if change in {"mutated", "hidden_quote"}:
        order.set_quote_quantity(change == "mutated")
    if change == "denied":
        order.apply(OrderDenied(order.trader_id, order.strategy_id, order.instrument_id,
                                order.client_order_id, "synthetic", UUID4(), 20_000_000))
    observed = harness.proposal_snapshot(order)
    before = order.to_dict()
    with pytest.raises(ValueError, match="native proposal"):
        harness.native_proposal(before if change == "mapping" else order)
    assert harness.proposal_snapshot(order) == observed
    assert order.to_dict() == before and order.venue_order_id is None


@pytest.mark.parametrize("operand", ["quantity", "price"])
@pytest.mark.parametrize("offset", ["up", "down", "tick", "minus_tick", "near_zero"])
def test_native_proposal_rejects_hidden_raw_precision(operand, offset):
    from nautilus_trader.model.objects import Price, Quantity
    from nautilus_trader.model.orders import LimitOrder
    from tests.v4.platform.fixtures import synthetic_accounting as harness

    base = harness.proposal_order()
    kind = Quantity if operand == "quantity" else Price
    raw = getattr(base, operand).raw
    tenth = kind.from_str("0.1").raw
    delta = {"up": tenth, "down": -tenth, "tick": 1, "minus_tick": -1, "near_zero": 1 - raw}[offset]
    value = kind.from_raw(raw + delta, 0)
    order = LimitOrder(
        base.trader_id, base.strategy_id, base.instrument_id, base.client_order_id, base.side,
        value if operand == "quantity" else base.quantity,
        value if operand == "price" else base.price, base.init_id, base.ts_init,
    )
    if offset != "near_zero":
        assert order.to_dict() == base.to_dict()
    assert getattr(order, operand).raw != raw
    before = harness.proposal_snapshot(order)
    with pytest.raises(ValueError, match="native proposal"):
        harness.native_proposal(order)
    assert harness.proposal_snapshot(order) == before


@pytest.mark.parametrize("field", ["bool", "float", "price", "price_alias", "key_alias", "display", "extra"])
def test_native_proposal_rejects_malformed_initial_options(field):
    from tests.v4.platform.fixtures import synthetic_accounting as harness

    class EqualText(str):
        def __eq__(self, other):
            return True

        __hash__ = str.__hash__

    order = harness.proposal_order()
    options = order.init_event.options
    if field in {"bool", "float"}:
        options["expire_time_ns"] = False if field == "bool" else 0.0
    elif field == "key_alias":
        options[EqualText("price")] = options.pop("price")
    elif field == "display":
        options["display_qty"] = EqualText("0")
    elif field == "extra":
        options["extra"] = None
    else:
        options["price"] = EqualText("0" if field == "price" else "942")
    before = harness.proposal_snapshot(order)
    with pytest.raises(ValueError, match="native proposal"):
        harness.native_proposal(order)
    assert harness.proposal_snapshot(order) == before


@pytest.mark.parametrize("fault", ["quantity", "price", "both", "event_client", "event_snapshot"])
def test_native_proposal_rejects_disguised_native_values(fault):
    from nautilus_trader.model.identifiers import ClientOrderId
    from nautilus_trader.model.objects import Price, Quantity
    from nautilus_trader.model.orders import LimitOrder
    from tests.v4.platform.fixtures import synthetic_accounting as harness

    class More(Quantity):
        def __str__(self):
            return "1"

        @staticmethod
        def from_str(text):
            return Quantity.from_str("2")

    class Higher(Price):
        def __str__(self):
            return "942"

        @staticmethod
        def from_str(text):
            return Price.from_str("943")

    class Other(ClientOrderId):
        @property
        def value(self):
            return "new"

        def __str__(self):
            return "new"

    base = harness.proposal_order()
    order = LimitOrder(
        base.trader_id, base.strategy_id, base.instrument_id, base.client_order_id, base.side,
        More(2, 0) if fault in {"quantity", "both"} else base.quantity,
        Higher(943, 0) if fault in {"price", "both"} else base.price, base.init_id, base.ts_init,
    )
    if fault.startswith("event"):
        clean = harness.proposal_snapshot(order)
        order.init_event.set_client_order_id(Other("other"))
        assert order.init_event.client_order_id != order.client_order_id
        if fault == "event_snapshot":
            assert harness.proposal_snapshot(order) != clean
            return
    else:
        assert order.quantity.raw > base.quantity.raw or order.price.raw > base.price.raw
    before = harness.proposal_snapshot(order)
    with pytest.raises(ValueError, match="native proposal"):
        harness.native_proposal(order)
    assert harness.proposal_snapshot(order) == before
