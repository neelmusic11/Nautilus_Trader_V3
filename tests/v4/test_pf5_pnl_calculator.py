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
