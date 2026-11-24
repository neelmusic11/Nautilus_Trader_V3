from __future__ import annotations

import importlib.util
import sys
from decimal import Decimal
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "ops/accounting-coordinator" / f"{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


ledger = _load("ledger")
attribution = _load("attribution")


def _event(*, source_identity="source", kind="TRADE_REALIZED_PNL"):
    return ledger.JournalEvent(
        idempotency_key="venue:external", event_type=kind,
        currency="USDT", asset="USDT", amount=Decimal("2"),
        event_time_ms=1, source_identity=source_identity,
        source_payload_hash="hash" if source_identity else None,
        postings=(ledger.Posting(
            "HOUSE", "HOUSE/UNATTRIBUTED", kind, Decimal("2"), "USDT", "USDT"
        ),),
    )


@pytest.mark.parametrize("evidence", [None, "", "unknown"])
def test_manual_external_or_unprovable_trade_never_guesses_owner(evidence):
    with pytest.raises(attribution.AttributionUnavailable):
        attribution.attribute_fill(
            _event(), venue_trade_id=evidence,
            evidence=None,
        )
    assert _event().postings[0].account_key == "HOUSE/UNATTRIBUTED"


def test_non_source_backed_projection_cannot_be_reclassified():
    with pytest.raises(attribution.AttributionUnavailable, match="source-backed"):
        attribution.attribute_fill(
            _event(source_identity=None), venue_trade_id="1",
            evidence=attribution.FillEvidence(
                strategy_id="S3", client_order_id="c", venue_order_id="o",
                venue_trade_id="1", instrument_id="BTC", position_side="LONG",
            ),
        )


def test_correction_or_unattributed_income_is_never_strategy_attributed():
    with pytest.raises(attribution.AttributionUnavailable, match="economic"):
        attribution.attribute_fill(
            _event(kind="UNATTRIBUTED"), venue_trade_id="1",
            evidence=attribution.FillEvidence(
                strategy_id="S3", client_order_id="c", venue_order_id="o",
                venue_trade_id="1", instrument_id="BTC", position_side="LONG",
            ),
        )


def test_nonzero_house_unattributed_is_an_explicit_display_only_blocker():
    unresolved = attribution.attribution_readiness((_event(),))
    assert unresolved.authoritative_display_eligible is False
    assert unresolved.block_reason == "nonzero HOUSE/UNATTRIBUTED strategy economics"
    assert unresolved.unattributed == ((
        "TRADE_REALIZED_PNL", "USDT", "USDT", Decimal("2"),
    ),)

    original = _event()
    attributed = attribution.attribute_fill(
        original, venue_trade_id="1",
        evidence=attribution.FillEvidence(
            strategy_id="S3", client_order_id="c", venue_order_id="o",
            venue_trade_id="1", instrument_id="BTC", position_side="LONG",
        ),
    )
    ready = attribution.attribution_readiness((original, attributed))
    assert ready.authoritative_display_eligible is True
    assert ready.block_reason is None
    assert ready.unattributed == ()


def test_opposing_unproved_source_events_cannot_net_into_display_eligibility():
    positive = _event()
    negative = ledger.JournalEvent(
        idempotency_key="venue:external-opposite",
        event_type=positive.event_type,
        currency=positive.currency,
        asset=positive.asset,
        amount=Decimal("-2"),
        event_time_ms=2,
        source_identity="source-opposite",
        source_payload_hash="hash-opposite",
        postings=(ledger.Posting(
            "HOUSE", "HOUSE/UNATTRIBUTED", positive.event_type,
            Decimal("-2"), positive.currency, positive.asset,
        ),),
    )
    readiness = attribution.attribution_readiness((positive, negative))
    assert readiness.authoritative_display_eligible is False
    assert readiness.unattributed == (
        ("TRADE_REALIZED_PNL", "USDT", "USDT", Decimal("-2")),
        ("TRADE_REALIZED_PNL", "USDT", "USDT", Decimal("2")),
    )


def test_attribution_and_root_compensation_pair_rebuilds_without_phantom_pnl():
    original = _event()
    reclassification = attribution.attribute_fill(
        original, venue_trade_id="1",
        evidence=attribution.FillEvidence(
            strategy_id="S3", client_order_id="c", venue_order_id="o",
            venue_trade_id="1", instrument_id="BTC", position_side="LONG",
        ),
    )
    inverse, root_correction = ledger.compensate_attributed_event(
        original, reclassification, identity="operator-fix", event_time_ms=3,
    )
    assert inverse.compensates_identity == reclassification.idempotency_key
    assert root_correction.compensates_identity == original.idempotency_key
    rebuilt = ledger.rebuild_projection(
        (original, reclassification, inverse, root_correction)
    )
    assert rebuilt.balances
    assert all(amount == 0 for amount in rebuilt.balances.values())

    restored_attribution = ledger.compensate_event(
        inverse, identity="operator-fix:restore-attribution", event_time_ms=4,
    )
    with pytest.raises(ValueError, match="unequal effective state"):
        ledger.rebuild_projection((
            original, reclassification, inverse, root_correction,
            restored_attribution,
        ))
    restored_root = ledger.compensate_event(
        root_correction, identity="operator-fix:restore-root", event_time_ms=4,
    )
    restored = ledger.rebuild_projection((
        original, reclassification, inverse, root_correction,
        restored_attribution, restored_root,
    ))
    assert restored.balance(
        "STRATEGY", "S3", "TRADE_REALIZED_PNL", "USDT", "USDT",
    ) == Decimal("2")
