"""PF5.2 versioned PnL calculator contract tests.

These tests are intentionally fixture-driven.  They exercise only immutable
journal/valuation evidence and the read-only API/export adapters; they do not
open a database connection, contact a venue, or mutate runtime state.
"""

from __future__ import annotations

import ast
import json
import csv
import io
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from nui.sdk.pnl_calculator import (
    CALCULATOR_ID,
    CALCULATOR_VERSION,
    CapitalSnapshot,
    CalculatorInput,
    JournalFact,
    PositionMark,
    ValuationEvidence,
    calculate,
)

FIXTURE = Path(__file__).parent / "fixtures" / "pnl_calculator_cases.json"
REPORTS = Path(__file__).parents[2] / "nui" / "manager" / "routers" / "reports.py"


def _load_report_adapters() -> dict:
    """Execute only the two pure report adapters in the dependency-light lane."""
    tree = ast.parse(REPORTS.read_text(encoding="utf-8"), filename=str(REPORTS))
    wanted = {
        "build_versioned_pnl_api_projection",
        "render_versioned_pnl_export_csv",
    }
    functions = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in wanted
    ]
    assert {node.name for node in functions} == wanted
    namespace = {"csv": csv, "io": io}
    exec(
        compile(ast.Module(body=functions, type_ignores=[]), str(REPORTS), "exec"),
        namespace,
    )
    return namespace


def _decimal(value):
    return None if value is None else Decimal(str(value))


def _input(raw: dict) -> CalculatorInput:
    return CalculatorInput(
        as_of_ms=int(raw["as_of_ms"]),
        journal_watermark=str(raw["journal_watermark"]),
        source_generation=str(raw["source_generation"]),
        journal_facts=tuple(
            JournalFact(
                identity=str(item["identity"]),
                economic_root=str(item["economic_root"]),
                strategy_id=str(item["strategy_id"]),
                component=str(item["component"]),
                amount=Decimal(str(item["amount"])),
                currency=str(item["currency"]),
                event_time_ms=int(item["event_time_ms"]),
                source_payload_hash=str(item["source_payload_hash"]),
                generation=str(item["generation"]),
                attribution_state=str(item.get("attribution_state", "ATTRIBUTED")),
            )
            for item in raw.get("journal_facts", [])
        ),
        positions=tuple(
            PositionMark(
                identity=str(item["identity"]),
                strategy_id=str(item["strategy_id"]),
                instrument_id=str(item["instrument_id"]),
                base_asset=str(item["base_asset"]),
                side=str(item["side"]),
                quantity=Decimal(str(item["quantity"])),
                entry_price=Decimal(str(item["entry_price"])),
                mark_price=Decimal(str(item["mark_price"])),
                quote_currency=str(item["quote_currency"]),
                valuation=ValuationEvidence(
                    asset=str(item["valuation"]["asset"]),
                    quote_currency=str(item["valuation"]["quote_currency"]),
                    price=Decimal(str(item["valuation"]["price"])),
                    valuation_time_ms=int(item["valuation"]["valuation_time_ms"]),
                    observed_time_ms=int(item["valuation"]["observed_time_ms"]),
                    source_identity=str(item["valuation"]["source_identity"]),
                    payload_hash=str(item["valuation"]["payload_hash"]),
                    generation=str(item["valuation"]["generation"]),
                ),
                conversion=(
                    ValuationEvidence(
                        asset=str(item["conversion"]["asset"]),
                        quote_currency=str(item["conversion"]["quote_currency"]),
                        price=Decimal(str(item["conversion"]["price"])),
                        valuation_time_ms=int(item["conversion"]["valuation_time_ms"]),
                        observed_time_ms=int(item["conversion"]["observed_time_ms"]),
                        source_identity=str(item["conversion"]["source_identity"]),
                        payload_hash=str(item["conversion"]["payload_hash"]),
                        generation=str(item["conversion"]["generation"]),
                    )
                    if item.get("conversion") is not None
                    else None
                ),
            )
            for item in raw.get("positions", [])
        ),
        capital=(
            CapitalSnapshot(
                opening_capital=Decimal(str(raw["capital"]["opening_capital"])),
                current_capital=Decimal(str(raw["capital"]["current_capital"])),
                margin_used=_decimal(raw["capital"].get("margin_used")),
                as_of_ms=int(raw["capital"]["as_of_ms"]),
                source_identity=str(raw["capital"]["source_identity"]),
                payload_hash=str(raw["capital"]["payload_hash"]),
                generation=str(raw["capital"]["generation"]),
            )
            if raw.get("capital") is not None
            else None
        ),
        valuation_max_age_ms=int(raw.get("valuation_max_age_ms", 30_000)),
    )


def _metric(projection, name: str):
    return projection.metrics[name]


def test_fixture_examples_cover_complete_replay_and_stale_cases():
    cases = json.loads(FIXTURE.read_text())
    assert cases["schema_version"] == "nt-v4-pnl-calculator-cases/v1"
    assert cases["status"] == "offline_fixture_only"
    assert cases["contract"] == "V4-PF5.2"
    assert {case["id"] for case in cases["cases"]} >= {
        "complete_futures",
        "replayed_order_is_identical",
        "stale_valuation_is_unknown",
        "unattributed_fact_is_unknown",
    }


def test_fixture_duplicate_keys_are_rejected():
    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    with pytest.raises(ValueError, match="duplicate JSON key"):
        json.loads(
            '{"metric": "known", "metric": "unknown"}',
            object_pairs_hook=reject_duplicate_keys,
        )


def test_high_precision_amount_remains_exact_decimal():
    request = CalculatorInput(
        as_of_ms=100,
        journal_watermark="epoch-precision:1",
        source_generation="generation-precision",
        journal_facts=(
            JournalFact(
                identity="precision-1",
                economic_root="precision-root-1",
                strategy_id="S3",
                component="TRADE_REALIZED_PNL",
                amount=Decimal("0.000000000000000001"),
                currency="USDT",
                event_time_ms=1,
                source_payload_hash="precision-hash-1",
                generation="generation-precision",
            ),
        ),
    )

    projection = calculate(request)
    assert projection.metrics["realized_pnl"].value == Decimal("0.000000000000000001")
    assert projection.metrics["net_pnl"].value == Decimal("0.000000000000000001")


def test_pure_calculator_and_adapters_have_no_transport_or_legacy_pnl_side_channel():
    calculator_source = (REPORTS.parents[2] / "sdk" / "pnl_calculator.py").read_text()
    assert "psycopg" not in calculator_source
    assert "requests" not in calculator_source
    assert "socket" not in calculator_source
    assert "subprocess" not in calculator_source
    assert (
        calculator_source.count("live_trades") == 1
    )  # prohibition is documentation only
    assert "float(" not in calculator_source

    reports_source = REPORTS.read_text(encoding="utf-8")
    tree = ast.parse(reports_source, filename=str(REPORTS))
    adapter_nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name
        in {
            "build_versioned_pnl_api_projection",
            "render_versioned_pnl_export_csv",
        }
    ]
    adapter_source = "\n".join(
        ast.unparse(ast.Module(body=node.body[1:], type_ignores=[]))
        if node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
        and isinstance(node.body[0].value.value, str)
        else ast.unparse(node)
        for node in adapter_nodes
    )
    assert "live_trades" not in adapter_source
    assert "psycopg" not in adapter_source
    assert "calculate" in adapter_source


@pytest.fixture
def projection_cut():
    case = next(c for c in json.loads(FIXTURE.read_text())["cases"] if c["id"] == "complete_futures")
    return _input(case["input"])


@pytest.mark.parametrize("age,state", [
    (-1, "UNKNOWN"), (0, "KNOWN"), (29_999, "KNOWN"),
    (30_000, "STALE"), (30_001, "STALE"), (150_000, "STALE"),
])
def test_projection_cut_capital(projection_cut, age, state):
    base = projection_cut
    capital = replace(base.capital, as_of_ms=base.as_of_ms - age)
    request = replace(base, capital=capital, valuation_max_age_ms=600_000)
    result = calculate(request)
    assert result.status == {"KNOWN": "COMPLETE", "UNKNOWN": "INCOMPLETE", "STALE": "STALE"}[state]
    assert result.metrics["net_pnl"] == calculate(base).metrics["net_pnl"]
    adapters = _load_report_adapters()
    api = adapters["build_versioned_pnl_api_projection"](request)
    exported = adapters["render_versioned_pnl_export_csv"](request)
    rows = {row["metric"]: row for row in csv.DictReader(io.StringIO(exported))}
    assert api["status"] == result.status
    for key in ("capital", "margin_used", "leverage", "return_pct", "drawdown",
                "drawdown_pct", "max_drawdown", "max_drawdown_pct"):
        metric = result.metrics[key]
        assert metric.state == api["metrics"][key]["state"] == rows[key]["state"] == state
        if state != "KNOWN":
            assert metric.reason and metric.value is api["metrics"][key]["value"] is None
            assert rows[key]["value"] == ""


@pytest.mark.parametrize("component", ["COMMISSION", "CAPITAL_TRANSFER"])
def test_projection_cut_future_fact_rejected(projection_cut, component):
    base = projection_cut
    future = replace(base.journal_facts[0], component=component, event_time_ms=base.as_of_ms + 1)
    with pytest.raises(ValueError, match="journal.*after"):
        calculate(replace(base, journal_facts=(future, *base.journal_facts[1:])))
    current = replace(future, event_time_ms=base.as_of_ms)
    calculate(replace(base, journal_facts=(current, *base.journal_facts[1:])))


@pytest.mark.parametrize("conflict", [False, True])
def test_projection_cut_repeated_position_rejected(projection_cut, conflict):
    base = projection_cut
    first = base.positions[0]
    other = replace(first, side="SHORT") if conflict else first
    with pytest.raises(ValueError, match="duplicate position"):
        calculate(replace(base, positions=(*base.positions, other)))


def test_projection_cut_hedge_legs_keep_distinct_identity(projection_cut):
    first = projection_cut.positions[0]
    other = replace(first, side="SHORT", identity="second-leg")
    result = calculate(replace(projection_cut, positions=(first, other)))
    assert result.status == "COMPLETE"
    assert result.metrics["unrealized_pnl"].value == 0
    assert result.metrics["notional"].value == 2 * first.quantity * first.mark_price


@pytest.mark.parametrize("component", ["OPENING_ALLOCATION", "CAPITAL_TRANSFER"])
def test_projection_cut_generation_applies_to_capital_facts(projection_cut, component):
    request = projection_cut
    fact = replace(request.journal_facts[0], identity="funds", component=component)
    mixed = replace(fact, generation="other")
    same = calculate(replace(request, journal_facts=(*request.journal_facts, fact)))
    assert same.metrics["net_pnl"] == calculate(request).metrics["net_pnl"]
    if component == "OPENING_ALLOCATION":
        assert same == calculate(request)
    result = calculate(replace(request, journal_facts=(*request.journal_facts, mixed)))
    assert result.status == "INCOMPLETE"
    assert "journal generation mismatch" in result.reasons
    for key in ("net_pnl", "return_pct", "drawdown", "max_drawdown", "drawdown_pct", "max_drawdown_pct"):
        assert result.metrics[key].state == "UNKNOWN"
        assert result.metrics[key].value is None


def test_projection_cut_stale_notional_blocks_leverage(projection_cut):
    result = calculate(replace(projection_cut, valuation_max_age_ms=0))
    assert result.metrics["margin_used"].known
    assert result.metrics["notional"].state == "STALE"
    assert result.metrics["leverage"].state == "STALE"
    assert result.metrics["leverage"].value is None


@pytest.mark.parametrize("component,state,currency", [
    ("CAPITAL_TRANSFER", "ATTRIBUTED", "USDT"),
    ("CAPITAL_TRANSFER", "SUSPENSE", "USDT"),
    ("CAPITAL_TRANSFER", "UNATTRIBUTED", "USDT"),
    ("OPENING_ALLOCATION", "SUSPENSE", "USDT"),
    ("OPENING_ALLOCATION", "ATTRIBUTED", "BTC"),
    ("OPENING_ALLOCATION", "ATTR\u0131BUTED", "USDT"),
    ("OPENING_ALLOCATION", "ATTRIBUTED", "U\u017fDT"),
])
def test_projection_cut_unproven_flow(projection_cut, component, state, currency):
    base = projection_cut
    fact = replace(base.journal_facts[0], identity="pending", component=component,
                   attribution_state=state, currency=currency)
    request = replace(base, journal_facts=(*base.journal_facts, fact))
    result = calculate(request)
    assert result.status == "INCOMPLETE"
    assert result.metrics["net_pnl"] == calculate(base).metrics["net_pnl"]
    adapters = _load_report_adapters()
    api = adapters["build_versioned_pnl_api_projection"](request)
    exported = adapters["render_versioned_pnl_export_csv"](request)
    rows = {row["metric"]: row for row in csv.DictReader(io.StringIO(exported))}
    for key in ("return_pct", "drawdown", "max_drawdown", "drawdown_pct", "max_drawdown_pct"):
        assert result.metrics[key].state == api["metrics"][key]["state"] == rows[key]["state"] == "UNKNOWN"
        assert result.metrics[key].reason and api["metrics"][key]["value"] is None
        assert rows[key]["value"] == ""


@pytest.mark.parametrize("state,currency", [
    ("ATTR\u0131BUTED", "USDT"), ("ATTRIBUTED", "U\u017fDT"),
])
def test_projection_cut_non_ascii_journal_tokens(projection_cut, state, currency):
    first, *others = projection_cut.journal_facts
    fact = replace(first, currency=currency, attribution_state=state)
    projection = calculate(replace(projection_cut, journal_facts=(fact, *others)))
    assert projection.status == "INCOMPLETE"
    assert not projection.metrics["net_pnl"].known


@pytest.mark.parametrize("field", ["side", "asset", "quote", "conversion"])
def test_projection_cut_non_ascii_position_tokens(projection_cut, field):
    mark = projection_cut.positions[0]
    with pytest.raises(ValueError, match="ASCII"):
        if field == "side":
            replace(mark, side="\u017fHORT")
        elif field == "asset":
            replace(mark.valuation, asset="U\u017fDT")
        elif field == "quote":
            replace(mark, quote_currency="U\u017fDT")
        else:
            replace(mark.valuation, quote_currency="U\u017fDT")


def test_projection_cut_ascii_case_compatibility(projection_cut):
    first, *others = projection_cut.journal_facts
    fact = replace(first, currency="usdt", attribution_state="attributed")
    mark, other = projection_cut.positions
    assert calculate(replace(
        projection_cut, journal_facts=(fact, *others),
        positions=(replace(mark, side="long"), other),
    )) == calculate(projection_cut)


def _marked_series(rows, reference="400"):
    from nui.sdk import pnl_calculator as pnl

    epoch = pnl.PerformanceEpoch("pool-1", "epoch-1", "gen-1", "wm-1", 1000, Decimal(reference))
    cuts = tuple(
        pnl.EquityCut(
            epoch, f"cut-{i}", i * 1000, i * 1000, kind,
            Decimal(before), Decimal(flow), Decimal(after),
        )
        for i, (kind, before, flow, after) in enumerate(rows, start=2)
    )
    return dict(epoch=epoch, cuts=cuts, expected_ids=tuple(c.cut_id for c in cuts),
                as_of_ms=cuts[-1].at_ms, complete=True)


@pytest.mark.parametrize("flow,final,expected", [
    (("380", "100", "480"), "456", ("0.9025", "1", "-9.75", "-9.75", "-39")),
    (("440", "-40", "400"), "360", ("0.99", "1.10", "-1", "-10", "-44")),
])
def test_segmented_plan_flows(flow, final, expected):
    from nui.sdk import pnl_calculator as pnl

    request = _marked_series([("EXTERNAL", *flow), ("MARK", final, "0", final)])
    result = pnl.segmented_performance(**request)
    assert result == pnl.segmented_performance(**request)
    assert result.method == "nt-v4-marked-equity/1" and result.epoch == request["epoch"]
    assert result.status == "COMPLETE" and result.breach_cut is None
    assert (result.index, result.high_water, result.return_pct, result.drawdown_pct,
            result.drawdown) == tuple(map(Decimal, expected))
    assert result.max_drawdown_pct == result.drawdown_pct
    assert result.max_drawdown == result.drawdown


@pytest.mark.parametrize("equity", ["0", "-1"])
def test_segmented_loss_survives_later_deposit(equity):
    from nui.sdk import pnl_calculator as pnl

    request = _marked_series([
        ("MARK", equity, "0", equity), ("EXTERNAL", "1", "100", "101"),
        ("MARK", "150", "0", "150"),
    ], reference="10")
    result = pnl.segmented_performance(**request)
    assert result.status == "CAPITAL_LOSS" and result.breach_cut == "cut-2"
    assert result.index is result.return_pct is result.drawdown_pct is result.max_drawdown_pct is None


def test_segmented_recurring_ratios_and_peak_are_context_independent():
    from decimal import Inexact, localcontext
    from nui.sdk import pnl_calculator as pnl

    request = _marked_series([
        ("MARK", "6", "0", "6"), ("EXTERNAL", "1", "1", "2"), ("MARK", "3", "0", "3"),
    ], reference="3")
    with localcontext() as ctx:
        ctx.prec = 3
        ctx.traps[Inexact] = True
        result = pnl.segmented_performance(**request)
    assert result.index == Decimal("0.5") and result.high_water == 2
    assert result.return_pct == -50 and result.drawdown_pct == -75
    assert result.drawdown == Decimal("-4.5")
    assert result.max_drawdown == -5
    assert result.max_drawdown_pct == Decimal("-83.333333333333333333")


@pytest.mark.parametrize("case", [
    "future", "stale", "unordered", "tied", "missing", "extra", "duplicate",
    "mismatch", "scope", "epoch", "generation", "watermark", "reference",
    "unresolved", "false_mark", "zero_external", "unbalanced", "binary",
    "nan", "too_precise", "too_large", "incomplete", "truthy", "no_terminal",
])
def test_segmented_rejects_unattested_or_impossible_cuts(case):
    from nui.sdk import pnl_calculator as pnl

    request = _marked_series([("EXTERNAL", "380", "100", "480"), ("MARK", "456", "0", "456")])
    first, last = request["cuts"]
    if case in {"scope", "epoch", "generation", "watermark", "reference"}:
        fields = {"scope": "scope_id", "epoch": "epoch_id", "generation": "source_generation",
                  "watermark": "journal_watermark", "reference": "reference_equity"}
        other = replace(first.epoch, **{fields[case]: Decimal(401) if case == "reference" else "other"})
        first = replace(first, epoch=other)
    elif case == "stale":
        last = replace(last, at_ms=33_000)
        request["as_of_ms"] = last.at_ms
    elif case == "duplicate":
        last = replace(last, cut_id=first.cut_id)
        request["expected_ids"] = (first.cut_id, first.cut_id)
    elif case in ("missing", "extra", "mismatch"):
        request["expected_ids"] = {
            "missing": ("cut-1", "cut-2", "cut-3"), "extra": ("cut-2",),
            "mismatch": ("cut-3", "cut-2"),
        }[case]
    elif case in ("incomplete", "truthy"):
        request["complete"] = False if case == "incomplete" else 1
    elif case == "no_terminal":
        last = replace(last, kind="EXTERNAL", flow=Decimal(1), after=Decimal(457))
    else:
        first = replace(first, **{
            "future": dict(valuation_ms=2001), "unordered": dict(at_ms=3001),
            "tied": dict(at_ms=3000), "unresolved": dict(kind="UNCLASSIFIED"),
            "false_mark": dict(kind="MARK"), "zero_external": dict(flow=Decimal(0), after=Decimal(380)),
            "unbalanced": dict(after=Decimal(479)), "binary": dict(flow=100.0),
            "nan": dict(before=Decimal("NaN")),
            # Balanced cuts: only NUMERIC(38,18) precision or range is invalid.
            "too_precise": dict(flow=Decimal("1e-19"), after=Decimal("380.0000000000000000001")),
            "too_large": dict(flow=Decimal("1e20"), after=Decimal("100000000000000000380")),
        }[case])
    request["cuts"] = (first, last)
    with pytest.raises(ValueError):
        pnl.segmented_performance(**request)


def test_segmented_exact_half_even_and_inventory_limit():
    from nui.sdk import pnl_calculator as pnl

    for before, expected in [("2.000000000000000001", "1"), ("2.000000000000000003", "1.000000000000000002")]:
        request = _marked_series([("MARK", before, "0", before)], reference="2")
        assert pnl.segmented_performance(**request).index == Decimal(expected)
    large = "99999999999999999999.999999999999999999"
    mark = ("MARK", large, "0", large)
    request = _marked_series([mark] * 128, reference=large)
    assert pnl.segmented_performance(**request).index == 1
    with pytest.raises(ValueError):
        pnl.segmented_performance(**_marked_series([mark] * 129, reference=large))


def test_segmented_does_not_reuse_pre_flow_equity_as_terminal_mark():
    from nui.sdk import pnl_calculator as pnl

    request = _marked_series([("EXTERNAL", "380", "100", "480"), ("MARK", "456", "0", "456")])
    first, last = request["cuts"]
    request["cuts"] = first, replace(last, valuation_ms=first.at_ms)
    with pytest.raises(ValueError):
        pnl.segmented_performance(**request)


def test_segmented_maximum_amount_and_percentage_have_distinct_peaks():
    from nui.sdk import pnl_calculator as pnl

    # 100 -> 50 loses 50%, while 300 -> 210 loses a larger 90 USDT.
    request = _marked_series([
        ("MARK", "50", "0", "50"), ("MARK", "300", "0", "300"),
        ("MARK", "210", "0", "210"), ("MARK", "310", "0", "310"),
    ], reference="100")
    result = pnl.segmented_performance(**request)
    assert result.drawdown == result.drawdown_pct == 0
    assert result.max_drawdown == -90
    assert result.max_drawdown_pct == -50


@pytest.mark.parametrize("count", [32, 128])
def test_segmented_isolates_mutable_process_defaults(monkeypatch, count):
    import decimal
    from nui.sdk import pnl_calculator as pnl

    request = _marked_series([("MARK", "400", "0", "400")] * count)
    with monkeypatch.context() as patch:
        patch.setattr(decimal.DefaultContext, "Emax", 100)
        patch.setattr(decimal.DefaultContext, "Emin", -100)
        patch.setattr(decimal.DefaultContext, "clamp", 1)
        patch.setattr(decimal.DefaultContext, "rounding", decimal.ROUND_UP)
        patch.setitem(decimal.DefaultContext.traps, decimal.Rounded, True)
        result = pnl.segmented_performance(**request)
    assert result.index == result.high_water == 1
    assert result.return_pct == result.drawdown_pct == result.drawdown == 0
    assert result.max_drawdown_pct == result.max_drawdown == 0


def test_complete_projection_is_exact_and_versioned():
    cases = json.loads(FIXTURE.read_text())["cases"]
    case = next(item for item in cases if item["id"] == "complete_futures")
    projection = calculate(_input(case["input"]))

    assert projection.status == "COMPLETE"
    assert projection.calculator_id == CALCULATOR_ID
    assert projection.calculator_version == CALCULATOR_VERSION
    for name, expected in case["expected"]["known_metrics"].items():
        assert _metric(projection, name).known is True
        assert _metric(projection, name).value == Decimal(expected)


def test_replay_and_differential_rebuild_are_order_independent():
    cases = json.loads(FIXTURE.read_text())["cases"]
    case = next(item for item in cases if item["id"] == "complete_futures")
    original = _input(case["input"])
    replayed = replace(
        original,
        journal_facts=tuple(reversed(original.journal_facts)),
        positions=tuple(reversed(original.positions)),
    )

    assert calculate(original) == calculate(replayed)


def test_stale_valuation_fails_closed_without_partial_unrealized_sum():
    cases = json.loads(FIXTURE.read_text())["cases"]
    case = next(item for item in cases if item["id"] == "stale_valuation_is_unknown")
    projection = calculate(_input(case["input"]))

    assert projection.status == "STALE"
    assert _metric(projection, "unrealized_pnl").known is False
    assert _metric(projection, "unrealized_pnl").state == "STALE"
    assert _metric(projection, "net_pnl").known is False


def test_unattributed_financial_fact_fails_closed():
    cases = json.loads(FIXTURE.read_text())["cases"]
    case = next(item for item in cases if item["id"] == "unattributed_fact_is_unknown")
    projection = calculate(_input(case["input"]))

    assert projection.status == "INCOMPLETE"
    assert _metric(projection, "realized_pnl").known is False
    assert _metric(projection, "net_pnl").known is False


def test_missing_capital_evidence_keeps_projection_incomplete():
    cases = json.loads(FIXTURE.read_text())["cases"]
    case = next(item for item in cases if item["id"] == "complete_futures")
    request = replace(_input(case["input"]), capital=None)

    projection = calculate(request)

    assert projection.status == "INCOMPLETE"
    assert _metric(projection, "capital").state == "UNKNOWN"
    assert _metric(projection, "leverage").state == "UNKNOWN"


def test_non_usdt_position_requires_and_uses_exact_conversion_evidence():
    cases = json.loads(FIXTURE.read_text())["cases"]
    case = next(item for item in cases if item["id"] == "converted_position")
    projection = calculate(_input(case["input"]))

    assert projection.status == "COMPLETE"
    assert _metric(projection, "basis").value == Decimal("20.20")
    assert _metric(projection, "valuation").value == Decimal("24.24")
    assert _metric(projection, "unrealized_pnl").value == Decimal("4.04")
    assert _metric(projection, "notional").value == Decimal("24.24")


def test_position_mark_must_match_signed_valuation_evidence():
    cases = json.loads(FIXTURE.read_text())["cases"]
    case = next(item for item in cases if item["id"] == "complete_futures")
    raw = json.loads(json.dumps(case["input"]))
    raw["positions"][0]["valuation"]["price"] = "999"

    with pytest.raises(ValueError, match="mark price must match valuation evidence"):
        _input(raw)


def test_journal_fact_generation_must_match_projection_generation():
    cases = json.loads(FIXTURE.read_text())["cases"]
    case = next(item for item in cases if item["id"] == "complete_futures")
    original = _input(case["input"])
    mixed_epoch = replace(
        original,
        journal_facts=(replace(original.journal_facts[0], generation="generation-2"),)
        + original.journal_facts[1:],
    )

    projection = calculate(mixed_epoch)
    assert projection.status == "INCOMPLETE"
    assert _metric(projection, "realized_pnl").known is False


def test_native_instrument_identity_uses_explicit_base_asset():
    cases = json.loads(FIXTURE.read_text())["cases"]
    case = next(item for item in cases if item["id"] == "complete_futures")
    raw = json.loads(json.dumps(case["input"]))
    raw["positions"][0]["instrument_id"] = "BTCUSDT-PERP.BINANCE"
    raw["positions"][0]["base_asset"] = "BTC"

    projection = calculate(_input(raw))
    assert projection.status == "COMPLETE"


def test_api_and_export_share_one_canonical_projection():
    cases = json.loads(FIXTURE.read_text())["cases"]
    case = next(item for item in cases if item["id"] == "complete_futures")
    adapters = _load_report_adapters()
    api = adapters["build_versioned_pnl_api_projection"](_input(case["input"]))
    rows = list(
        csv.DictReader(
            io.StringIO(
                adapters["render_versioned_pnl_export_csv"](_input(case["input"]))
            )
        )
    )

    assert api["calculator"] == {
        "id": CALCULATOR_ID,
        "version": CALCULATOR_VERSION,
    }
    exported = {row["metric"]: row for row in rows}
    for name, metric in api["metrics"].items():
        assert exported[name]["state"] == metric["state"]
        assert exported[name]["value"] == metric["value"]
        assert int(exported[name]["as_of_ms"]) == api["as_of_ms"]


def test_duplicate_identity_with_different_fact_is_rejected():
    cases = json.loads(FIXTURE.read_text())["cases"]
    case = next(item for item in cases if item["id"] == "complete_futures")
    original = _input(case["input"])
    conflicting = replace(
        original,
        journal_facts=original.journal_facts
        + (replace(original.journal_facts[0], amount=Decimal("99")),),
    )

    with pytest.raises(ValueError, match="conflicting journal identity"):
        calculate(conflicting)


def test_identical_duplicate_replay_is_idempotent():
    cases = json.loads(FIXTURE.read_text())["cases"]
    case = next(item for item in cases if item["id"] == "complete_futures")
    original = _input(case["input"])
    replayed = replace(
        original,
        journal_facts=original.journal_facts + (original.journal_facts[0],),
    )

    assert calculate(original) == calculate(replayed)


@pytest.mark.parametrize("precision,strict", [(3, False), (28, False), (128, False), (3, True)])
@pytest.mark.parametrize("opening,status", [("1000", "INCOMPLETE"), ("20000000000000000000", "COMPLETE")])
def test_monetary_context_report_and_export(projection_cut, precision, strict, monkeypatch, opening, status):
    import decimal

    fact = replace(projection_cut.journal_facts[0],
                   amount=Decimal("-12345678901234567890.123456789012345678"))
    request = replace(projection_cut, journal_facts=(fact,),
                      capital=replace(projection_cut.capital, opening_capital=Decimal(opening)))
    adapters = _load_report_adapters()
    with decimal.localcontext() as ctx, monkeypatch.context() as patch:
        ctx.prec = precision
        ctx.rounding = decimal.ROUND_UP
        ctx.traps[decimal.Inexact] = ctx.traps[decimal.Rounded] = strict
        ctx.clear_flags()
        for target in (ctx, decimal.DefaultContext):
            patch.setattr(target, "clamp", 1)
            patch.setattr(target, "rounding", decimal.ROUND_UP)
            if strict:
                patch.setattr(target, "Emax", 5)
                patch.setattr(target, "Emin", -5)
                patch.setitem(target.traps, decimal.Inexact, True)
        report = calculate(request)
        api = adapters["build_versioned_pnl_api_projection"](request)
        exported = adapters["render_versioned_pnl_export_csv"](request)
        control = calculate(projection_cut)
        assert not any(ctx.flags.values())
    assert report.status == api["status"] == status
    assert report.metrics["return_pct"].known == (status == "COMPLETE")
    rows = {row["metric"]: row for row in csv.DictReader(io.StringIO(exported))}
    for key, expected in (
        ("realized_pnl", str(fact.amount)),
        ("net_pnl", "-12345678901234567855.123456789012345678"),
    ):
        assert report.metrics[key].value == Decimal(expected)
        assert api["metrics"][key]["value"] == rows[key]["value"] == expected
    assert str(control.metrics["max_drawdown_pct"].value) == "-0.1732244493937144271219995051"
    assert str(control.metrics["return_pct"].value) == "4.38500"
    assert control.metrics["leverage"].value == 2


def test_monetary_context_cancellation(projection_cut):
    facts = tuple(
        replace(projection_cut.journal_facts[i], component="TRADE_REALIZED_PNL",
                amount=Decimal(amount))
        for i, amount in enumerate((
            "12345678901234567890.123456789012345678", "0.000000000000000001",
            "-12345678901234567890.123456789012345678",
        ))
    )
    report = calculate(replace(projection_cut, journal_facts=facts))
    assert report.metrics["realized_pnl"].value == Decimal("1e-18")
    assert report.metrics["net_pnl"].value == Decimal("35.000000000000000001")


def test_monetary_context_three_factor_short(projection_cut):
    from fractions import Fraction

    leg = projection_cut.positions[1]
    price = Decimal("99999999999999999999.999999999999999999")
    mark = replace(leg.valuation, price=price, quote_currency="EUR")
    conversion = replace(leg.valuation, asset="EUR", price=price, source_identity="fx")
    position = replace(leg, quantity=price, mark_price=price, quote_currency="EUR",
                       instrument_id="ETH/EUR", valuation=mark, conversion=conversion)
    report = calculate(replace(projection_cut, positions=(position,)))
    unit = Fraction(price)
    assert Fraction(report.metrics["valuation"].value) == unit ** 3
    assert Fraction(report.metrics["basis"].value) == 200 * unit ** 2
    assert Fraction(report.metrics["unrealized_pnl"].value) == (200 - unit) * unit ** 2


def test_monetary_context_rejects_inexact_amount(projection_cut):
    from decimal import Inexact

    fact = replace(projection_cut.journal_facts[0], amount=Decimal("1E+250"))
    with pytest.raises(Inexact):
        calculate(replace(projection_cut, journal_facts=(fact,)))


@pytest.mark.parametrize("quantity,margin,expected", [
    # Exact coefficients 5**41 and 3*5**40 end in ...25 and ...75.
    ("1", 2**41, "0.0000000000004547473508864641189575195312"),
    ("3", 2**40, "0.000000000002728484105318784713745117188"),
])
def test_monetary_context_leverage_half_even(projection_cut, quantity, margin, expected):
    leg = projection_cut.positions[0]
    one = Decimal(1)
    position = replace(leg, quantity=Decimal(quantity), mark_price=one,
                       valuation=replace(leg.valuation, price=one))
    request = replace(projection_cut, positions=(position,),
                      capital=replace(projection_cut.capital, margin_used=Decimal(margin)))
    adapters = _load_report_adapters()
    api = adapters["build_versioned_pnl_api_projection"](request)
    exported = adapters["render_versioned_pnl_export_csv"](request)
    rows = {row["metric"]: row for row in csv.DictReader(io.StringIO(exported))}
    assert api["metrics"]["leverage"]["value"] == rows["leverage"]["value"] == expected


@pytest.mark.parametrize("margin", ["1E-1000000", "1E+1000050"])
def test_monetary_context_leverage_exponent(projection_cut, margin):
    from decimal import Overflow, Underflow

    capital = replace(projection_cut.capital, margin_used=Decimal(margin))
    with pytest.raises(Overflow if margin.startswith("1E-") else Underflow):
        calculate(replace(projection_cut, capital=capital))


@pytest.mark.parametrize("entry,loss", [
    ("100", "0"), ("117", "0"), ("117.5", "0"),
    ("117.500000000000000001", "-0.000000000000000002"),
    ("125.75", "-16.50"),
])
def test_admission_values_single_cut(projection_cut, entry, loss, monkeypatch):
    from decimal import Inexact, localcontext
    from nui.sdk import pnl_calculator as pnl
    from ntv4.risk_admission import PF5_REQUIRED_METRICS

    first, second = projection_cut.positions
    request = replace(projection_cut, positions=(replace(first, entry_price=Decimal(entry)), second))
    calls = []

    def measure(cut):
        calls.append(cut)
        return calculate(cut)

    monkeypatch.setattr(pnl, "calculate", measure)
    with localcontext() as ctx:
        ctx.prec = 3
        ctx.traps[Inexact] = True
        view = pnl.calculate_admission_values(request, strategy_id="S3")
    assert calls == [request]
    assert view.strategy_id == "S3"
    assert view.projection == calculate(request)
    assert view.projection.status == "COMPLETE"
    api = pnl.projection_to_api(view.projection)
    assert "negative_upnl" not in api["metrics"]
    assert set(view.values) == set(PF5_REQUIRED_METRICS)
    assert view.values["negative_upnl"] == loss
    for key in set(view.values) - {"negative_upnl"}:
        assert view.values[key] == api["metrics"][key]["value"]
    with pytest.raises(TypeError):
        view.values["negative_upnl"] = "0"


@pytest.mark.parametrize("case", [
    "empty_journal", "empty_inventory", "mixed_journal", "mixed_inventory",
    "mutable_journal", "mutable_inventory",
    "stale_price", "stale_capital", "zero_margin", "missing_margin", "generation",
    "unknown_attribution", "future_capital", "wrong_strategy", "transfer",
])
def test_admission_values_unavailable(projection_cut, case):
    from nui.sdk import pnl_calculator as pnl

    base = projection_cut
    fact = base.journal_facts[0]
    leg = base.positions[0]
    capital = base.capital
    override = {
        "empty_journal": dict(journal_facts=()),
        "empty_inventory": dict(positions=()),
        "mutable_journal": dict(journal_facts=list(base.journal_facts)),
        "mutable_inventory": dict(positions=list(base.positions)),
        "mixed_journal": dict(journal_facts=(*base.journal_facts[1:], replace(fact, strategy_id="X"))),
        "mixed_inventory": dict(positions=(base.positions[1], replace(leg, strategy_id="X"))),
        "stale_price": dict(valuation_max_age_ms=1),
        "stale_capital": dict(capital=replace(capital, as_of_ms=base.as_of_ms - 30_000)),
        "zero_margin": dict(capital=replace(capital, margin_used=Decimal(0))),
        "missing_margin": dict(capital=replace(capital, margin_used=None)),
        "generation": dict(journal_facts=(replace(fact, generation="other"),)),
        "unknown_attribution": dict(journal_facts=(replace(fact, attribution_state="UNKNOWN"),)),
        "future_capital": dict(capital=replace(capital, as_of_ms=base.as_of_ms + 1)),
        "wrong_strategy": {},
        "transfer": dict(journal_facts=(replace(fact, component="CAPITAL_TRANSFER"),)),
    }[case]
    with pytest.raises(ValueError):
        pnl.calculate_admission_values(
            replace(base, **override), strategy_id="X" if case == "wrong_strategy" else "S3",
        )


@pytest.mark.parametrize("value", ["10.25", "-10.25", "0", "-0", "10.250", "1E+2"])
def test_replay_scale_permutations_preserve_report_text(projection_cut, value):
    from itertools import permutations
    from nui.sdk.pnl_calculator import calculate_admission_values

    fact, *rest = projection_cut.journal_facts
    shortest = replace(fact, amount=Decimal(value))
    copies = (shortest, *(replace(fact, amount=shortest.amount.quantize(Decimal(unit)))
                         for unit in ("1E-8", "1E-10")))
    adapters = _load_report_adapters()

    def outputs(rows):
        cut = replace(projection_cut, journal_facts=(*rows, *rest))
        return (
            adapters["build_versioned_pnl_api_projection"](cut),
            adapters["render_versioned_pnl_export_csv"](cut),
            calculate_admission_values(cut, strategy_id="S3").values,
        )

    expected = outputs((shortest,))
    for rows in permutations(copies):
        assert outputs(rows) == expected
    # A lone observation keeps the supplied scale, including trailing zeros.
    assert outputs(copies[-1:])[2]["realized_pnl"] == (
        format(copies[-1].amount, "f") if shortest.amount else "0"
    )


@pytest.mark.parametrize("field", ["source_payload_hash", "amount"])
def test_replay_scale_does_not_mask_conflicts(projection_cut, field):
    first = projection_cut.journal_facts[0]
    replay = replace(first, amount=first.amount.quantize(Decimal("1E-10")))
    other = replace(replay, **{field: Decimal("10.2500000001") if field == "amount" else "changed"})
    for rows in ((first, replay, other), (other, replay, first)):
        with pytest.raises(ValueError, match="conflicting journal identity"):
            calculate(replace(projection_cut, journal_facts=rows))


@pytest.mark.parametrize("field", ["currency", "attribution_state"])
@pytest.mark.parametrize("padded", [False, True])
@pytest.mark.parametrize("first_invalid", [False, True])
def test_replay_scale_cannot_hide_invalid_token(projection_cut, field, padded, first_invalid):
    from enum import Enum

    class Token(str, Enum):
        currency = "USDT"
        attribution_state = "ATTRIBUTED"

    valid, *rest = projection_cut.journal_facts
    amount = valid.amount.quantize(Decimal("1E-8")) if padded else valid.amount
    invalid = replace(valid, amount=amount, **{field: Token[field]})
    assert invalid == valid
    assert calculate(replace(projection_cut, journal_facts=(invalid, *rest))).status == "INCOMPLETE"
    pair = (invalid, valid) if first_invalid else (valid, invalid)
    with pytest.raises(ValueError, match="conflicting journal identity"):
        calculate(replace(projection_cut, journal_facts=(*pair, *rest)))


def test_replay_scale_mixed_signed_zero(projection_cut):
    from nui.sdk.pnl_calculator import projection_to_api

    first, *rest = projection_cut.journal_facts
    zero = replace(first, amount=Decimal("0.00"))
    negative = replace(first, amount=Decimal("-0.00"))

    def report(*rows):
        return projection_to_api(calculate(replace(projection_cut, journal_facts=(*rows, *rest))))

    assert report(zero, negative) == report(negative, zero) == report(zero)


@pytest.mark.parametrize("field", [
    "request", "position", "fact",
    "mutable_journal", "mutable_positions",
])
def test_exact_records_reject_substitutes(projection_cut, field):
    from types import SimpleNamespace

    def substitute(row):
        return SimpleNamespace(**{
            key: value for key, value in vars(row).items()
            if key not in {"source_identity", "source_payload_hash", "payload_hash"}
        })

    cut = projection_cut
    leg, *others = cut.positions
    first, *rest = cut.journal_facts
    if field == "request":
        cut = substitute(cut)
    elif field == "fact":
        cut = replace(cut, journal_facts=(substitute(first), *rest))
    elif field == "mutable_journal":
        cut = replace(cut, journal_facts=list(cut.journal_facts))
    elif field == "mutable_positions":
        cut = replace(cut, positions=list(cut.positions))
    else:
        cut = replace(cut, positions=(substitute(leg), *others))

    with pytest.raises(TypeError, match="evidence"):
        calculate(cut)
    adapters = _load_report_adapters()
    for name in ("build_versioned_pnl_api_projection", "render_versioned_pnl_export_csv"):
        with pytest.raises(TypeError, match="evidence"):
            adapters[name](cut)


@pytest.mark.parametrize("field", ["capital", "valuation", "conversion"])
@pytest.mark.parametrize("absent", [True, False])
def test_exact_records_unknown_observations(projection_cut, field, absent):
    from types import SimpleNamespace
    from nui.sdk.pnl_calculator import calculate_admission_values

    cut = projection_cut
    if field == "conversion":
        cases = json.loads(FIXTURE.read_text())["cases"]
        cut = _input(next(item["input"] for item in cases if item["id"] == "converted_position"))
        # The FX example lacks journal rows. Supply this same-strategy,
        # same-generation synthetic journal so the valid control can compare.
        cut = replace(cut, journal_facts=projection_cut.journal_facts)
    leg, *rest = cut.positions
    row = getattr(cut if field == "capital" else leg, field)
    invalid = None if absent else SimpleNamespace(**{
        key: value for key, value in vars(row).items()
        if key not in {"source_identity", "payload_hash"}
    })
    if field == "capital":
        bad = replace(cut, capital=invalid)
    else:
        bad = replace(cut, positions=(replace(leg, **{field: invalid}), *rest))

    report = calculate(bad)
    assert report.status == "INCOMPLETE"
    assert report.metrics["realized_pnl"] == calculate(cut).metrics["realized_pnl"]
    adapters = _load_report_adapters()
    api = adapters["build_versioned_pnl_api_projection"](bad)
    exported = adapters["render_versioned_pnl_export_csv"](bad)
    rows = {row["metric"]: row for row in csv.DictReader(io.StringIO(exported))}
    names = ("capital", "margin_used") if field == "capital" else ("unrealized_pnl", "net_pnl")
    for name in (*names, "leverage", "return_pct", "drawdown"):
        assert report.metrics[name].state == api["metrics"][name]["state"] == rows[name]["state"] == "UNKNOWN"
        assert report.metrics[name].value is api["metrics"][name]["value"] is None
        assert rows[name]["value"] == ""
    control = calculate_admission_values(cut, strategy_id=leg.strategy_id)
    assert control.projection.status == "COMPLETE"
    with pytest.raises(ValueError, match="comparison requires a complete projection"):
        calculate_admission_values(bad, strategy_id=leg.strategy_id)


def _replay_path(cut, balances):
    first = cut.journal_facts[0]
    facts = tuple(
        replace(first, amount=Decimal(after - before), identity=f"fact-{i}", economic_root=f"root-{i}",
                source_payload_hash=f"hash-{i}", event_time_ms=i)
        for i, (before, after) in enumerate(zip(balances, balances[1:]))
    )
    capital = replace(cut.capital, opening_capital=Decimal(balances[0]),
                      current_capital=Decimal(balances[-1]))
    return replace(cut, positions=(), capital=capital, journal_facts=facts)


@pytest.mark.parametrize("path,amount,pct,current,current_pct", [
    ((100, 50, 200), -50, -50, 0, 0),
    ((100, 50, 200, 140), -60, -50, -60, -30),
    ((100, 75, 200, 150, 400, 300), -100, -25, -100, -25),
    ((100, 200, 110, 400, 300), -100, -45, -100, -25),
    ((100, 100), 0, 0, 0, 0),
])
def test_replay_drawdown_uses_each_peak(projection_cut, path, amount, pct, current, current_pct):
    cut = _replay_path(projection_cut, path)
    report = calculate(cut)
    assert report.status == "COMPLETE"
    assert calculate(replace(cut, journal_facts=cut.journal_facts[::-1])) == report
    adapters = _load_report_adapters()
    api = adapters["build_versioned_pnl_api_projection"](cut)
    csv_text = adapters["render_versioned_pnl_export_csv"](cut)
    rows = {row["metric"]: row for row in csv.DictReader(io.StringIO(csv_text))}
    for key, value in {
        "max_drawdown": amount, "max_drawdown_pct": pct,
        "drawdown": current, "drawdown_pct": current_pct,
    }.items():
        assert report.metrics[key].value == value
        assert api["metrics"][key]["value"] == rows[key]["value"]
        assert Decimal(rows[key]["value"]) == value


def test_replay_drawdown_includes_terminal_mark(projection_cut):
    cut = _replay_path(projection_cut, (100, 100))
    leg = projection_cut.positions[0]
    loss = replace(leg, quantity=Decimal(1), entry_price=leg.mark_price + 30)
    report = calculate(replace(cut, positions=(loss,)))
    assert report.status == "COMPLETE"
    for suffix in ("", "_pct"):
        assert report.metrics["drawdown" + suffix].value == -30
        assert report.metrics["max_drawdown" + suffix].value == -30


@pytest.mark.parametrize("path", [
    (0, 100), (-1, 100), (100, 0), (100, -1),
    (100, 0, 200), (100, -1, 200), (100, 150, 0, 200),
])
def test_replay_drawdown_nonpositive_percentage_hold(projection_cut, path):
    cut = _replay_path(projection_cut, path)
    report = calculate(cut)
    assert report.status == "INCOMPLETE"
    assert report.metrics["net_pnl"].value == path[-1] - path[0]
    adapters = _load_report_adapters()
    api = adapters["build_versioned_pnl_api_projection"](cut)
    csv_text = adapters["render_versioned_pnl_export_csv"](cut)
    rows = {row["metric"]: row for row in csv.DictReader(io.StringIO(csv_text))}
    for key in ("drawdown_pct", "max_drawdown_pct", "return_pct"):
        metric = report.metrics[key]
        assert metric.state == "UNKNOWN" and metric.reason
        assert metric.value is api["metrics"][key]["value"] is None
        assert rows[key]["value"] == ""


def test_replay_drawdown_terminal_loss_blocks_comparison(projection_cut):
    from nui.sdk.pnl_calculator import calculate_admission_values

    cut = _replay_path(projection_cut, (100, 100))
    leg = projection_cut.positions[0]
    loss = replace(leg, quantity=Decimal(1), entry_price=leg.mark_price + 100)
    cut = replace(cut, positions=(loss,))
    assert calculate(cut).metrics["net_pnl"].value == -100
    with pytest.raises(ValueError, match="comparison requires a complete projection"):
        calculate_admission_values(cut, strategy_id=leg.strategy_id)


@pytest.mark.parametrize("tied,expected", [(False, -50), (True, -20)])
def test_replay_drawdown_timestamp_before_identity(projection_cut, tied, expected):
    cut = _replay_path(projection_cut, (100, 50, 200))
    loss, gain = cut.journal_facts
    loss = replace(loss, identity="z")
    gain = replace(gain, identity="a", event_time_ms=loss.event_time_ms if tied else gain.event_time_ms)
    for facts in ((loss, gain), (gain, loss)):
        report = calculate(replace(cut, journal_facts=facts))
        assert report.status == "COMPLETE"
        assert report.metrics["max_drawdown_pct"].value == expected


def _policy_evidence(request):
    from nui.sdk.pnl_calculator import PolicyCut, EntitlementCheckpoint

    cut = PolicyCut(
        account_uid="synthetic-1", accounting_epoch="epoch-1", strategy_id="S3",
        execution_identity_sha256="a" * 64, journal_root_sha256="b" * 64,
        source_generation=request.source_generation, journal_watermark=request.journal_watermark,
        as_of_ms=request.as_of_ms, policy_revision="policy-1", policy_sha256="c" * 64,
        checkpoint_sha256="d" * 64,
    )
    return cut, EntitlementCheckpoint(cut, Decimal(390), Decimal(400), complete=True)


@pytest.mark.parametrize("raw,maximum,entry,capital,loss,equity", [
    ("390", "400", "100", "390", "0", "390"),
    ("500", "400", "125.75", "400", "-16.5", "383.5"),
    ("-1", "400", "100", "0", "0", "0"),
    ("-0", "400", "117.5", "0", "0", "0"),
    ("10", "400", "125.75", "10", "-16.5", "0"),
    ("390", "0", "100", "0", "0", "0"),
    ("99999999999999999999.999999999999999999", "99999999999999999999.999999999999999999",
     "117.500000000000000001", "99999999999999999999.999999999999999999",
     "-0.000000000000000002", "99999999999999999999.999999999999999997"),
])
def test_policy_equity_exact_once(projection_cut, raw, maximum, entry, capital, loss, equity, monkeypatch):
    from decimal import Inexact, Rounded, localcontext
    from nui.sdk import pnl_calculator as pnl

    first, second = projection_cut.positions
    request = replace(projection_cut, positions=(replace(first, entry_price=Decimal(entry)), second))
    cut, cp = _policy_evidence(request)
    cp = replace(cp, raw_entitlement=Decimal(raw), hard_capital_maximum=Decimal(maximum))
    prior = pnl.calculate_admission_values(request, strategy_id="S3")
    calls = []

    def observed(value):
        calls.append(value)
        return calculate(value)

    monkeypatch.setattr(pnl, "calculate", observed)
    with localcontext() as ctx:
        ctx.prec = 2
        ctx.traps[Inexact] = ctx.traps[Rounded] = True
        ctx.clear_flags()
        result = pnl.calculate_policy_equity(request, expected=cut, checkpoint=cp)
        assert not any(ctx.flags.values())
    assert calls == [request]
    assert result.method == "nt-v4-policy-equity/1"
    assert result.checkpoint == cp
    assert result.c_policy == Decimal(capital)
    assert result.negative_upnl == Decimal(loss)
    assert result.e_policy == Decimal(equity)
    assert all(not v.is_signed() for v in (result.e_policy, result.c_policy))
    assert pnl.calculate_policy_equity(request, expected=cut, checkpoint=cp) == result
    assert pnl.calculate_admission_values(request, strategy_id="S3") == prior
    assert not hasattr(result, "entry_admitted") and not hasattr(result, "e_admit")


@pytest.mark.parametrize("field,value", [
    ("account_uid", "other"), ("accounting_epoch", "new"), ("strategy_id", "S5"),
    ("source_generation", "different"), ("journal_watermark", "next"), ("as_of_ms", 199999),
    ("execution_identity_sha256", "e" * 64), ("journal_root_sha256", "e" * 64),
    ("policy_revision", "policy-2"), ("policy_sha256", "e" * 64),
    ("checkpoint_sha256", "f" * 64),
])
def test_policy_equity_exact_binding(projection_cut, field, value):
    from nui.sdk.pnl_calculator import calculate_policy_equity

    cut, cp = _policy_evidence(projection_cut)
    with pytest.raises(ValueError, match="binding"):
        calculate_policy_equity(projection_cut, expected=replace(cut, **{field: value}), checkpoint=cp)


@pytest.mark.parametrize("case", [
    "missing", "partial", "truthy", "float", "nan", "precision", "range", "negative_limit",
    "empty_epoch", "null_policy", "null_root", "no_checkpoint", "padded", "clock", "future",
    "generation", "watermark", "wrong_strategy", "stale_mark", "stale_balance",
])
def test_policy_equity_unavailable(projection_cut, case):
    from nui.sdk.pnl_calculator import calculate_policy_equity

    request = projection_cut
    cut, cp = _policy_evidence(request)
    fields = {
        "partial": dict(complete=False), "truthy": dict(complete=1),
        "float": dict(raw_entitlement=1.0), "nan": dict(raw_entitlement=Decimal("sNaN")),
        "precision": dict(raw_entitlement=Decimal("1e-19")),
        "range": dict(hard_capital_maximum=Decimal("1e20")),
        "negative_limit": dict(hard_capital_maximum=Decimal("-1")),
    }
    changes = {
        "empty_epoch": dict(accounting_epoch=""), "null_policy": dict(policy_sha256="0" * 64),
        "null_root": dict(journal_root_sha256="0" * 64), "no_checkpoint": dict(checkpoint_sha256=None),
        "padded": dict(account_uid=" uid"), "clock": dict(as_of_ms=200000.0),
        "future": dict(as_of_ms=200001), "generation": dict(source_generation="other"),
        "watermark": dict(journal_watermark="other"), "wrong_strategy": dict(strategy_id="S5"),
    }
    cut = replace(cut, **changes.get(case, {}))
    cp = None if case == "missing" else replace(cp, cut=cut, **fields.get(case, {}))
    if case == "stale_mark":
        request = replace(request, valuation_max_age_ms=1)
    if case == "stale_balance":
        request = replace(request, capital=replace(request.capital, as_of_ms=170000))
    with pytest.raises(ValueError):
        calculate_policy_equity(request, expected=cut, checkpoint=cp)


def _ceiling_pin(kind, record):
    from dataclasses import asdict
    from hashlib import sha256

    raw = json.dumps(
        {"schema": "nt-v4-" + kind + "/1", "record": asdict(record)},
        sort_keys=True, separators=(",", ":"), default=lambda d: format(d, "f"),
    )
    return sha256(raw.encode("ascii")).hexdigest()


def _ceiling_case(request, *, collateral="380", gross="1500", leverage="3", age=0):
    from nui.sdk import pnl_calculator as pnl

    cut, checkpoint = _policy_evidence(request)
    funds = pnl.NormalizedCollateral(
        cut=cut, observed_ms=cut.as_of_ms - age, currency="USDT",
        ceiling=Decimal(collateral), includes_unrealized=True,
        treasury_reconciled=True, liabilities_covered=True, margin_covered=True,
        holds_covered=True, eligibility_covered=True, suspense_resolved=True,
        conversions_complete=True, pending_orders_complete=True,
        conflict_free=True, complete=True,
    )
    limits = pnl.GrossLimits(checkpoint, Decimal(gross), Decimal(leverage))
    return dict(
        expected=cut, collateral=funds, limits=limits,
        expected_collateral_sha256=_ceiling_pin("collateral", funds),
        expected_limits_sha256=_ceiling_pin("gross-limits", limits),
    )


@pytest.mark.parametrize("entry,collateral,gross,leverage,admit,ceiling", [
    ("100", "500", "5000", "3", "390", "1170"),
    ("125.75", "380", "1500", "3", "373.5", "1120.5"),
    ("125.75", "360", "1500", "3", "360", "1080"),
    ("125.75", "360", "1010", "3", "360", "1010"),
    ("125.75", "360", "1080", "3", "360", "1080"),
    ("125.75", "0", "1500", "3", "0", "0"),
    ("125.75", "360", "0", "3", "360", "0"),
    ("125.75", "360", "1500", "0", "360", "0"),
    ("100", "1e-18", "1", "1e-18", "1e-18", "1e-36"),
])
def test_capital_ceiling_exact(projection_cut, monkeypatch, entry, collateral,
                               gross, leverage, admit, ceiling):
    from decimal import Inexact, Rounded, localcontext
    from nui.sdk import pnl_calculator as pnl

    first, second = projection_cut.positions
    request = replace(projection_cut, positions=(replace(first, entry_price=Decimal(entry)), second))
    args = _ceiling_case(request, collateral=collateral, gross=gross, leverage=leverage, age=29_999)
    policy = pnl.calculate_policy_equity
    calls = []

    def count(*a, **kw):
        calls.append(a[0])
        return policy(*a, **kw)

    monkeypatch.setattr(pnl, "calculate_policy_equity", count)
    with localcontext() as ctx:
        ctx.prec = 2
        ctx.traps[Inexact] = ctx.traps[Rounded] = True
        ctx.clear_flags()
        result = pnl.calculate_capital_ceilings(request, **args)
        assert not any(ctx.flags.values())
    assert calls == [request]
    assert result.method == "nt-v4-capital-ceilings/1"
    assert result.e_admit == Decimal(admit)
    assert result.gross_ceiling == Decimal(ceiling)
    assert result.collateral_sha256 == args["expected_collateral_sha256"]
    assert result.limits_sha256 == args["expected_limits_sha256"]
    assert result.policy.checkpoint == args["limits"].checkpoint
    assert not hasattr(result, "entry_admitted")
    assert result == pnl.calculate_capital_ceilings(request, **args)


@pytest.mark.parametrize("field", [
    "includes_unrealized", "treasury_reconciled", "liabilities_covered",
    "margin_covered", "holds_covered", "eligibility_covered", "suspense_resolved",
    "conversions_complete", "pending_orders_complete", "conflict_free", "complete",
])
@pytest.mark.parametrize("value", [False, None, 1])
def test_capital_ceiling_requires_complete_coverage(projection_cut, field, value):
    from nui.sdk import pnl_calculator as pnl

    args = _ceiling_case(projection_cut)
    args["collateral"] = replace(args["collateral"], **{field: value})
    args["expected_collateral_sha256"] = _ceiling_pin("collateral", args["collateral"])
    with pytest.raises(ValueError, match="collateral"):
        pnl.calculate_capital_ceilings(projection_cut, **args)


@pytest.mark.parametrize("age", [-1, 30_000, 30_001, 200_001])
def test_capital_ceiling_time_boundary(projection_cut, age):
    from nui.sdk import pnl_calculator as pnl

    args = _ceiling_case(projection_cut, age=age)
    with pytest.raises(ValueError, match="collateral"):
        pnl.calculate_capital_ceilings(projection_cut, **args)


@pytest.mark.parametrize("field", ["ceiling", "hard_gross_maximum", "leverage_maximum"])
@pytest.mark.parametrize("bad", [
    Decimal("-1"), Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity"),
    Decimal("1e20"), Decimal("1e-19"), 1, 1.0, True, None,
])
def test_capital_ceiling_invalid_amounts(projection_cut, field, bad):
    from nui.sdk import pnl_calculator as pnl

    args = _ceiling_case(projection_cut)
    source = "collateral" if field == "ceiling" else "limits"
    args[source] = replace(args[source], **{field: bad})
    kind = "collateral" if source == "collateral" else "gross-limits"
    args["expected_" + source + "_sha256"] = _ceiling_pin(kind, args[source])
    with pytest.raises(ValueError, match="invalid"):
        pnl.calculate_capital_ceilings(projection_cut, **args)


@pytest.mark.parametrize("change", [
    "record", "time", "maximum", "raw", "gross", "leverage", "pin",
    "swapped", "policy", "generation", "currency", "incomplete", "boolean-time",
])
def test_capital_ceiling_detached_record(projection_cut, change):
    from nui.sdk import pnl_calculator as pnl

    args = _ceiling_case(projection_cut)
    funds, limits = args["collateral"], args["limits"]
    cp = limits.checkpoint
    if change == "record":
        funds = replace(funds, ceiling=Decimal(381))
    elif change == "time":
        funds = replace(funds, observed_ms=funds.observed_ms - 1)
    elif change == "maximum":
        limits = replace(limits, checkpoint=replace(cp, hard_capital_maximum=Decimal(405)))
    elif change == "raw":
        limits = replace(limits, checkpoint=replace(cp, raw_entitlement=Decimal(389)))
    elif change == "gross":
        limits = replace(limits, hard_gross_maximum=Decimal(1501))
    elif change == "leverage":
        limits = replace(limits, leverage_maximum=Decimal(4))
    elif change == "pin":
        args["expected_collateral_sha256"] = "0" * 64
    elif change == "swapped":
        args["expected_limits_sha256"] = args["expected_collateral_sha256"]
    elif change in ("policy", "currency", "boolean-time"):
        if change == "policy":
            funds = replace(funds, cut=replace(funds.cut, policy_revision="new"))
        elif change == "currency":
            funds = replace(funds, currency="USD")
        else:
            funds = replace(funds, observed_ms=True)
        args["expected_collateral_sha256"] = _ceiling_pin("collateral", funds)
    else:
        if change == "generation":
            cp = replace(cp, cut=replace(cp.cut, source_generation="other"))
        else:
            cp = replace(cp, complete=False)
        limits = replace(limits, checkpoint=cp)
        args["expected_limits_sha256"] = _ceiling_pin("gross-limits", limits)
    args.update(collateral=funds, limits=limits)
    with pytest.raises(ValueError):
        pnl.calculate_capital_ceilings(projection_cut, **args)


@pytest.mark.parametrize("entry", ["1e-200", "117.5" + "0" * 145 + "1"])
def test_capital_ceiling_unrepresentable_replay(projection_cut, entry):
    from nui.sdk import pnl_calculator as pnl

    first, second = projection_cut.positions
    req = replace(projection_cut, positions=(replace(first, entry_price=Decimal(entry)), second))
    args = _ceiling_case(req, collateral="400", leverage="1.234567890123456789")
    with pytest.raises(ValueError, match="inexact ceiling replay"):
        pnl.calculate_capital_ceilings(req, **args)


@pytest.mark.parametrize("observed", [0, True, -1])
def test_capital_ceiling_early_observation(projection_cut, observed):
    from nui.sdk import pnl_calculator as pnl

    req = replace(
        projection_cut, as_of_ms=10_000,
        capital=replace(projection_cut.capital, as_of_ms=10_000),
        journal_facts=tuple(replace(row, event_time_ms=i)
                            for i, row in enumerate(projection_cut.journal_facts)),
        positions=tuple(replace(p, valuation=replace(
            p.valuation, valuation_time_ms=9000, observed_time_ms=9500,
        )) for p in projection_cut.positions),
    )
    args = _ceiling_case(req)
    funds = replace(args["collateral"], observed_ms=observed)
    args.update(collateral=funds, expected_collateral_sha256=_ceiling_pin("collateral", funds))
    if observed == 0:
        assert pnl.calculate_capital_ceilings(req, **args).gross_ceiling == Decimal(1140)
    else:
        with pytest.raises(ValueError, match="collateral"):
            pnl.calculate_capital_ceilings(req, **args)


@pytest.mark.parametrize("entry", ["1e-200", "117.5" + "0" * 165 + "1"])
def test_policy_replay_arithmetic_unavailable(projection_cut, entry):
    from nui.sdk import pnl_calculator as pnl

    first, second = projection_cut.positions
    req = replace(projection_cut, positions=(replace(first, entry_price=Decimal(entry)), second))
    cut, checkpoint = _policy_evidence(req)
    with pytest.raises(ValueError, match="inexact") as caught:
        pnl.calculate_policy_equity(req, expected=cut, checkpoint=checkpoint)
    assert isinstance(caught.value.__cause__, ArithmeticError)


@pytest.mark.parametrize("path", ["journal", "duplicate", "capital", "mark", "conversion"])
@pytest.mark.parametrize("generation", ["mismatch", "lookalike"])
@pytest.mark.parametrize("ceiling", [True, False])
def test_policy_original_generations(projection_cut, path, generation, ceiling):
    from nui.sdk import pnl_calculator as pnl

    class Alias(str):
        pass

    req = projection_cut
    token = Alias(req.source_generation) if generation == "lookalike" else "unrelated"
    first, *rest = req.journal_facts
    leg, second = req.positions
    if path in ("journal", "duplicate"):
        rows = (first,) if path == "duplicate" else ()
        req = replace(req, journal_facts=(*rows, replace(first, generation=token), *rest))
    elif path == "capital":
        req = replace(req, capital=replace(req.capital, generation=token))
    else:
        if path == "conversion":
            fx = replace(leg.valuation, asset="EUR", price=Decimal("1"), generation=token)
            leg = replace(leg, quote_currency="EUR", valuation=replace(leg.valuation, quote_currency="EUR"),
                          conversion=fx)
        else:
            leg = replace(leg, valuation=replace(leg.valuation, generation=token))
        req = replace(req, positions=(leg, second))
    cut, checkpoint = _policy_evidence(req)
    with pytest.raises(ValueError, match="generation"):
        if ceiling:
            pnl.calculate_capital_ceilings(req, **_ceiling_case(req))
        else:
            pnl.calculate_policy_equity(req, expected=cut, checkpoint=checkpoint)


def _gross_args(req, rows=None, *, proposed="new", complete=True):
    from nui.sdk import pnl_calculator as pnl

    args = _ceiling_case(req)
    if rows is None:
        def order(client, native, size, price):
            return pnl.PendingIncrease(
                client, native, "BTC/USDT", Decimal(size), Decimal(price),
                True, req.as_of_ms - 1, req.source_generation, "source-" + client,
            )
        rows = (order("working", "native-1", 2, 110), order("new", None, 1, 415))
    record = pnl.GrossInventory(
        args["expected"], req.positions, req.valuation_max_age_ms, rows, proposed, complete,
    )
    return dict(**args, pending=rows, proposed_client_id=proposed, inventory_complete=complete,
                expected_exposure_sha256=_ceiling_pin("gross-exposure", record))


@pytest.mark.parametrize("price,within", [
    ("414.999999999999999999", True), ("415", True), ("415.000000000000000001", False)
])
def test_gross_exposure_boundary(projection_cut, price, within):
    from decimal import Inexact, Rounded, localcontext
    from nui.sdk import pnl_calculator as pnl

    req = projection_cut
    working, proposed = _gross_args(req)["pending"]
    proposed = replace(proposed, price_usdt=Decimal(price))
    args = _gross_args(req, (working, proposed, proposed, working))
    with localcontext() as ctx:
        ctx.prec = 2
        ctx.traps[Inexact] = ctx.traps[Rounded] = True
        ctx.clear_flags()
        result = pnl.calculate_gross_exposure(req, **args)
        assert not any(ctx.flags.values())
    assert result.method == "nt-v4-gross-exposure/1"
    assert result.inventory_sha256 == args["expected_exposure_sha256"]
    assert result.ceilings.gross_ceiling == Decimal("1140")
    assert result.open_gross == Decimal("505")
    assert result.pending_gross == Decimal("220") + Decimal(price)
    assert result.gross_after == Decimal("725") + Decimal(price)
    assert result.within_ceiling is within
    assert not hasattr(result, "entry_admitted")


@pytest.mark.parametrize("field,bad", [
    ("conservative", False), ("conservative", 1), ("generation", "old"),
    ("observed_ms", 170000), ("observed_ms", 200001), ("observed_ms", True),
    ("client_id", " "), ("native_id", ""), ("instrument_id", "BTC/USDT "),
    ("source_ref", "bad\x00ref"), ("remaining", Decimal("-1")), ("remaining", Decimal(0)),
    ("remaining", Decimal("1e-19")), ("price_usdt", Decimal("-0")), ("price_usdt", 110),
    ("price_usdt", Decimal("1e20")), ("price_usdt", Decimal("NaN")),
])
def test_gross_exposure_rejects_repinned_order(projection_cut, field, bad):
    from nui.sdk import pnl_calculator as pnl

    working, new = _gross_args(projection_cut)["pending"]
    rows = (replace(working, **{field: bad}), new)
    with pytest.raises(ValueError):
        pnl.calculate_gross_exposure(projection_cut, **_gross_args(projection_cut, rows))


@pytest.mark.parametrize("case", [
    "missing", "assigned", "client-conflict", "alias", "price-conflict", "partial",
    "truthy", "list", "pin", "limit-pin", "collateral-pin", "moved-mark", "freshness",
])
def test_gross_exposure_requires_coherent_inventory(projection_cut, case):
    from nui.sdk import pnl_calculator as pnl

    req = projection_cut
    working, new = _gross_args(req)["pending"]
    rows = {
        "missing": (working,),
        "assigned": (working, replace(new, native_id="native-2")),
        "client-conflict": (working, new, replace(working, native_id=None)),
        "alias": (working, new, replace(working, client_id="another")),
        "price-conflict": (working, new, replace(working, price_usdt=Decimal(111))),
        "list": [working, new],
    }.get(case, (working, new))
    args = _gross_args(req, rows, complete={"partial": False, "truthy": 1}.get(case, True))
    for name, key in (("pin", "exposure"), ("limit-pin", "limits"), ("collateral-pin", "collateral")):
        if case == name:
            args[f"expected_{key}_sha256"] = "1" * 64
    if case == "moved-mark":
        leg, other = req.positions
        req = replace(req, positions=(replace(leg, quantity=Decimal(1)), other))
    if case == "freshness":
        req = replace(req, valuation_max_age_ms=req.valuation_max_age_ms + 1)
    with pytest.raises(ValueError):
        pnl.calculate_gross_exposure(req, **args)


@pytest.mark.parametrize("leg", [0, 1])
@pytest.mark.parametrize("price", ["0", "-0"])
def test_gross_exposure_rejects_zero_entry_even_repinned(projection_cut, leg, price):
    from nui.sdk import pnl_calculator as pnl

    positions = list(projection_cut.positions)
    positions[leg] = replace(positions[leg], entry_price=Decimal(price))
    req = replace(projection_cut, positions=tuple(positions))
    assert calculate(req).status == "COMPLETE"  # Reporting v1 remains unchanged.
    with pytest.raises(ValueError):
        pnl.calculate_gross_exposure(req, **_gross_args(req))


@pytest.mark.parametrize("long_price,short_price", [(110, 110), (109, 109), (110, 109), (109, 110)])
def test_gross_exposure_one_mark_per_instrument(projection_cut, long_price, short_price):
    from nui.sdk import pnl_calculator as pnl

    leg = projection_cut.positions[0]

    def marked(side, entry, price):
        mark = replace(leg.valuation, price=Decimal(price))
        return replace(leg, identity=side, side=side, entry_price=Decimal(entry),
                       mark_price=mark.price, valuation=mark)

    req = replace(projection_cut, positions=(
        marked("LONG", 120, long_price), marked("SHORT", 100, short_price),
    ))
    working, new = _gross_args(req)["pending"]
    args = _gross_args(req, (working, replace(new, price_usdt=Decimal(395))))
    assert calculate(req).status == "COMPLETE"
    if long_price == short_price:
        result = pnl.calculate_gross_exposure(req, **args)
        assert result.open_gross == 4 * long_price
        assert result.ceilings.gross_ceiling == 1050
        assert not result.within_ceiling
    else:
        with pytest.raises(ValueError):
            pnl.calculate_gross_exposure(req, **args)


@pytest.mark.parametrize("asset", [" BTC", "BTC ", "BTC\x00"])
def test_gross_exposure_bad_asset_text(projection_cut, asset):
    from nui.sdk import pnl_calculator as pnl

    leg, other = projection_cut.positions
    leg = replace(leg, base_asset=asset, valuation=replace(leg.valuation, asset=asset))
    req = replace(projection_cut, positions=(leg, other))
    assert calculate(req).status == "COMPLETE"
    with pytest.raises(ValueError):
        pnl.calculate_gross_exposure(req, **_gross_args(req))


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("boundary", ["policy", "ceilings"])
@pytest.mark.parametrize("conflict", ["mark", "conversion", "consistent"])
def test_policy_coherent_hedge_valuation(projection_cut, reverse, boundary, conflict):
    from nui.sdk import pnl_calculator as pnl

    leg = projection_cut.positions[0]

    def marked(side, entry, price, rate):
        mark = replace(leg.valuation, quote_currency="EUR", price=Decimal(price))
        fx = replace(leg.valuation, asset="EUR", source_identity="fx", price=Decimal(rate))
        return replace(leg, identity=side, side=side, entry_price=Decimal(entry), quote_currency="EUR",
                       mark_price=mark.price, valuation=mark, conversion=fx)

    legs = (marked("LONG", 120, 120, 1),
            marked("SHORT", 100, 100 if conflict == "mark" else 120,
                   "0.5" if conflict == "conversion" else 1))
    req = replace(projection_cut, positions=legs[::-1] if reverse else legs)
    assert calculate(req).status == "COMPLETE"

    def replay():
        if boundary == "policy":
            cut, cp = _policy_evidence(req)
            return pnl.calculate_policy_equity(req, expected=cut, checkpoint=cp).e_policy
        return pnl.calculate_capital_ceilings(req, **_ceiling_case(req)).gross_ceiling

    if conflict == "consistent":
        assert replay() == (350 if boundary == "policy" else 1050)
    else:
        with pytest.raises(ValueError, match="conflicting"):
            replay()


@pytest.mark.parametrize("boundary", ["policy", "ceilings"])
@pytest.mark.parametrize("field,value", [
    ("entry_price", Decimal("0")), ("entry_price", Decimal("-0")),
    ("identity", " p"), ("source_identity", "source\x00"), ("payload_hash", "hash "),
])
def test_policy_original_mark_shape(projection_cut, boundary, field, value):
    from nui.sdk import pnl_calculator as pnl

    leg, other = projection_cut.positions
    if field in ("source_identity", "payload_hash"):
        leg = replace(leg, valuation=replace(leg.valuation, **{field: value}))
    else:
        leg = replace(leg, **{field: value})
    req = replace(projection_cut, positions=(leg, other))
    with pytest.raises(ValueError):
        if boundary == "policy":
            cut, cp = _policy_evidence(req)
            pnl.calculate_policy_equity(req, expected=cut, checkpoint=cp)
        else:
            pnl.calculate_capital_ceilings(req, **_ceiling_case(req))


@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("code", ["EUR", "eur", "EuR"])
@pytest.mark.parametrize("boundary", ["policy", "ceilings"])
def test_policy_fx_asset_identity(projection_cut, reverse, code, boundary):
    from nui.sdk import pnl_calculator as pnl

    def marked(leg, quote, rate):
        mark = replace(leg.valuation, quote_currency=quote)
        fx = replace(projection_cut.positions[0].valuation, asset=quote, price=Decimal(rate),
                     source_identity="fx", payload_hash="fx-root")
        return replace(leg, quote_currency=quote, valuation=mark, conversion=fx)

    first, second = projection_cut.positions
    legs = (marked(replace(first, entry_price=Decimal(125)), "EUR", 1), marked(second, code, 2))
    req = replace(projection_cut, positions=legs[::-1] if reverse else legs)
    assert calculate(req).status == "COMPLETE"
    with pytest.raises(ValueError, match="conflicting conversion"):
        if boundary == "policy":
            cut, cp = _policy_evidence(req)
            pnl.calculate_policy_equity(req, expected=cut, checkpoint=cp)
        else:
            pnl.calculate_capital_ceilings(req, **_ceiling_case(req))


@pytest.mark.parametrize("path,hidden", [
    ("expected", "account_uid"), ("funds", "ceiling"), ("funds_cut", "source_generation"),
    ("limits", "hard_gross_maximum"), ("checkpoint", "raw_entitlement"),
    ("checkpoint_cut", "policy_revision"), ("position", "quantity"),
    ("mark", "price"), ("working", "remaining"), ("proposal", "price_usdt"),
])
def test_pin_record_cannot_omit_a_declared_field(projection_cut, path, hidden):
    from dataclasses import fields
    from nui.sdk import pnl_calculator as pnl

    req = projection_cut
    args = _gross_args(req)
    cut = args["expected"]
    funds = replace(args["collateral"], cut=replace(cut))
    checkpoint = replace(args["limits"].checkpoint, cut=replace(cut))
    limits = replace(args["limits"], checkpoint=checkpoint)
    record = {
        "expected": cut, "funds": funds, "funds_cut": funds.cut, "limits": limits,
        "checkpoint": checkpoint, "checkpoint_cut": checkpoint.cut, "position": req.positions[1],
        "mark": req.positions[1].valuation, "working": args["pending"][0],
        "proposal": args["pending"][1],
    }[path]
    schema = {f.name: f for f in fields(type(record))}
    del schema[hidden]
    object.__setattr__(record, "__dataclass_fields__", schema)
    inventory = pnl.GrossInventory(
        cut, req.positions, req.valuation_max_age_ms, args["pending"], "new", True,
    )
    args.update(
        collateral=funds, limits=limits,
        expected_collateral_sha256=_ceiling_pin("collateral", funds),
        expected_limits_sha256=_ceiling_pin("gross-limits", limits),
        expected_exposure_sha256=_ceiling_pin("gross-exposure", inventory),
    )
    with pytest.raises(ValueError, match="pin record"):
        pnl.calculate_gross_exposure(req, **args)


@pytest.mark.parametrize("extra", ["unused", "__dataclass_fields__"])
def test_pin_record_rejects_unlisted_fields_even_with_the_original_digest(projection_cut, extra):
    from nui.sdk import pnl_calculator as pnl

    args = _gross_args(projection_cut)
    funding = args["collateral"]
    value = dict(type(funding).__dataclass_fields__) if extra == "__dataclass_fields__" else 1
    object.__setattr__(funding, extra, value)
    with pytest.raises(ValueError, match="pin record"):
        pnl.calculate_capital_ceilings(
            projection_cut, expected=args["expected"], collateral=funding, limits=args["limits"],
            expected_collateral_sha256=args["expected_collateral_sha256"],
            expected_limits_sha256=args["expected_limits_sha256"],
        )


@pytest.mark.parametrize("path", [
    "request", "capital", "fact", "position", "mark", "cut", "checkpoint",
    "funds", "funds_cut", "limits", "checkpoint_cut", "working", "proposal",
])
def test_pin_record_missing_field_is_unavailable(projection_cut, path):
    from dataclasses import fields
    from nui.sdk import pnl_calculator as pnl

    req = projection_cut
    args = _gross_args(req)
    cut = args["expected"]
    funds = args["collateral"] = replace(args["collateral"], cut=replace(cut))
    checkpoint = replace(args["limits"].checkpoint, cut=replace(cut))
    limits = args["limits"] = replace(args["limits"], checkpoint=checkpoint)
    record = {
        "request": req, "capital": req.capital, "fact": req.journal_facts[0],
        "position": req.positions[0], "mark": req.positions[0].valuation,
        "cut": cut, "checkpoint": checkpoint, "funds": funds, "funds_cut": funds.cut,
        "limits": limits, "checkpoint_cut": checkpoint.cut, "working": args["pending"][0],
        "proposal": args["pending"][1],
    }[path]
    for field in fields(type(record)):
        original = getattr(record, field.name)
        object.__delattr__(record, field.name)
        try:
            if path not in {"working", "proposal", "funds", "funds_cut", "limits"}:
                with pytest.raises(ValueError, match="pin record"):
                    pnl.calculate_policy_equity(req, expected=cut, checkpoint=checkpoint)
            if path not in {"working", "proposal"}:
                with pytest.raises(ValueError, match="pin record"):
                    pnl.calculate_capital_ceilings(
                        req, expected=cut, collateral=funds, limits=limits,
                        expected_collateral_sha256=args["expected_collateral_sha256"],
                        expected_limits_sha256=args["expected_limits_sha256"],
                    )
            with pytest.raises(ValueError, match="pin record"):
                pnl.calculate_gross_exposure(req, **args)
        finally:
            object.__setattr__(record, field.name, original)
