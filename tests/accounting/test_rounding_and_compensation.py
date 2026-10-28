from __future__ import annotations

import importlib.util
import sys
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
COORDINATOR = ROOT / "ops" / "accounting-coordinator"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, COORDINATOR / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ledger = _load("ledger")
reconciliation = _load("reconciliation")


def test_strategy_amount_truncates_toward_zero_and_keeps_exact_house_residual():
    positive = ledger.allocate_strategy_amount(
        amount=Decimal("1.234999999999999999"), strategy_key="s1",
        component="FUNDING", currency="USDT", asset="USDT",
    )
    negative = ledger.allocate_strategy_amount(
        amount=Decimal("-1.234999999999999999"), strategy_key="s1",
        component="FUNDING", currency="USDT", asset="USDT",
    )
    assert [posting.amount for posting in positive] == [
        Decimal("1.234"), Decimal("0.000999999999999999")
    ]
    assert [posting.amount for posting in negative] == [
        Decimal("-1.234"), Decimal("-0.000999999999999999")
    ]
    assert positive[1].account_key == negative[1].account_key == "HOUSE/ROUNDING"
    assert sum(p.amount for p in positive) == Decimal("1.234999999999999999")
    assert sum(p.amount for p in negative) == Decimal("-1.234999999999999999")


def test_compensation_is_new_inverse_event_and_never_mutates_original():
    original = ledger.cash_movement_journal_event(
        identity="deposit-1", event_type="DEPOSIT", asset="USDT",
        amount=Decimal("5.123456789012345678"), event_time_ms=1_000,
    )
    before = original.canonical_bytes()
    compensation = ledger.compensate_event(
        original, identity="operator-correction-1", event_time_ms=2_000,
    )
    assert original.canonical_bytes() == before
    assert compensation.event_type == "CORRECTION"
    assert compensation.amount == -original.amount
    assert compensation.compensates_identity == original.idempotency_key
    assert all(
        correction.amount == -source.amount
        for source, correction in zip(original.postings, compensation.postings)
    )
    assert [posting.component for posting in compensation.postings] == [
        posting.component for posting in original.postings
    ]


def test_compensation_of_rounded_event_preserves_revision_012_rounding_shape():
    postings = ledger.allocate_strategy_amount(
        amount=Decimal("1.2345"), strategy_key="s1", component="FUNDING",
        currency="USDT", asset="USDT",
    )
    original = ledger.JournalEvent(
        idempotency_key="original", event_type="FUNDING", currency="USDT",
        asset="USDT", amount=Decimal("1.2345"), event_time_ms=1,
        postings=postings,
    )
    correction = ledger.compensate_event(original, identity="fix", event_time_ms=2)
    assert correction.postings[1].account_key == "HOUSE/ROUNDING"
    assert correction.postings[1].component == "ROUNDING"
    assert correction.postings[1].amount == Decimal("-0.0005")


def test_opening_allocation_cannot_be_compensated_as_ordinary_movement():
    opening = ledger.JournalEvent(
        idempotency_key="reset-opening", event_type="OPENING_ALLOCATION",
        currency="USDT", asset="USDT", amount=Decimal("100"), event_time_ms=1,
        postings=(ledger.Posting(
            "HOUSE", "HOUSE/UNATTRIBUTED", "OPENING_ALLOCATION",
            Decimal("100"), "USDT", "USDT",
        ),),
    )
    with pytest.raises(ValueError, match="opening allocation"):
        ledger.compensate_event(opening, identity="unsupported", event_time_ms=2)


def test_projection_rebuild_is_decimal_for_decimal_equal_to_incremental():
    events = [
        ledger.cash_movement_journal_event(
            identity="deposit", event_type="DEPOSIT", asset="USDT",
            amount=Decimal("5.000000000000000001"), event_time_ms=1,
        ),
        ledger.cash_movement_journal_event(
            identity="withdraw", event_type="WITHDRAWAL", asset="USDT",
            amount=Decimal("-1.999999999999999999"), event_time_ms=2,
        ),
    ]
    incremental = ledger.LedgerProjection()
    for event in events:
        incremental.apply(event)
    rebuilt = ledger.rebuild_projection(reversed(events))
    assert rebuilt.canonical_bytes() == incremental.canonical_bytes()
    assert rebuilt.balances == incremental.balances


def test_compensation_neutralizes_original_reconciliation_economics():
    originals = [
        ledger.JournalEvent(
            idempotency_key="pnl", event_type="TRADE_REALIZED_PNL",
            currency="USDT", asset="USDT", amount=Decimal("2"),
            event_time_ms=1,
            postings=(ledger.Posting("HOUSE", "HOUSE/UNATTRIBUTED", "TRADE_REALIZED_PNL", Decimal("2"), "USDT", "USDT"),),
        ),
        ledger.cash_movement_journal_event(
            identity="deposit", event_type="DEPOSIT", asset="USDT",
            amount=Decimal("5"), event_time_ms=2,
        ),
        ledger.JournalEvent(
            idempotency_key="unknown", event_type="UNATTRIBUTED",
            currency="USDT", asset="USDT", amount=Decimal("3"),
            event_time_ms=3,
            postings=(ledger.Posting("HOUSE", "HOUSE/UNATTRIBUTED", "UNATTRIBUTED", Decimal("3"), "USDT", "USDT"),),
        ),
    ]
    events = originals + [
        ledger.compensate_event(event, identity=f"fix-{index}", event_time_ms=10 + index)
        for index, event in enumerate(originals)
    ]
    result = reconciliation.reconcile_futures(
        baseline_wallet=Decimal("100"), journal_events=events,
        observed_wallet=Decimal("100"), unrealized_pnl=Decimal("0"),
        observed_margin_balance=Decimal("100"),
    )
    assert ledger.futures_realized_total(events) == Decimal("0")
    assert result.expected_wallet == Decimal("100")
    assert result.blocked is False


def test_correction_of_correction_restores_original_economics():
    original = ledger.cash_movement_journal_event(
        identity="deposit-chain", event_type="DEPOSIT", asset="USDT",
        amount=Decimal("10"), event_time_ms=1,
    )
    correction = ledger.compensate_event(
        original, identity="first", event_time_ms=2,
    )
    restored = ledger.compensate_event(
        correction, identity="second", event_time_ms=3,
    )

    effective = ledger.economically_effective_events(
        (original, correction, restored)
    )
    assert effective == (original,)
    result = reconciliation.reconcile_futures(
        baseline_wallet=Decimal("100"),
        journal_events=(original, correction, restored),
        observed_wallet=Decimal("110"), unrealized_pnl=Decimal("0"),
        observed_margin_balance=Decimal("110"),
    )
    assert result.blocked is False


def test_correction_graph_cycle_fails_closed():
    first = ledger.cash_movement_journal_event(
        identity="cycle-a", event_type="DEPOSIT", asset="USDT",
        amount=Decimal("1"), event_time_ms=1,
    )
    second = ledger.compensate_event(first, identity="cycle-b", event_time_ms=2)
    first = replace(
        first, event_type="CORRECTION",
        compensates_identity=second.idempotency_key,
    )
    with pytest.raises(ValueError, match="cycle"):
        ledger.economically_effective_events((first, second))
