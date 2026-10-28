"""Exact Phase-3 strategy attribution without changing pool economics.

The Phase-2 venue-backed journal event remains the one pool-economic event.
This module creates only append-only, zero-net ownership reclassifications.
Unproven evidence raises :class:`AttributionUnavailable`; callers must leave
the original amount in ``HOUSE/UNATTRIBUTED`` rather than guess an owner.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN
from typing import Iterable

from ledger import (
    HOUSE_ROUNDING,
    HOUSE_UNATTRIBUTED,
    STRATEGY_QUANTUM,
    JournalEvent,
    Posting,
    _decimal_text,
    validate_attribution_correction_topology,
)


class AttributionUnavailable(ValueError):
    """Exact immutable ownership or valuation evidence is incomplete."""


@dataclass(frozen=True)
class AttributionReadiness:
    """Diagnostic only; Phase 3 does not enforce or reject entries."""

    authoritative_display_eligible: bool
    block_reason: str | None
    unattributed: tuple[tuple[str, str, str, Decimal], ...]


@dataclass(frozen=True)
class FillEvidence:
    strategy_id: str
    client_order_id: str
    venue_order_id: str
    venue_trade_id: str
    instrument_id: str
    position_side: str
    commission_amount: Decimal | None = None
    commission_asset: str | None = None
    commission_currency: str | None = None
    fee_price: Decimal | None = None
    fee_price_source: str | None = None
    fee_price_at_ms: int | None = None
    order_event_id: int | None = None
    pool_id: str | None = None

    def __post_init__(self) -> None:
        required = (
            self.strategy_id, self.client_order_id, self.venue_order_id,
            self.venue_trade_id, self.instrument_id,
        )
        if any(not isinstance(value, str) or not value.strip() for value in required):
            raise AttributionUnavailable("fill evidence lacks exact immutable identity")
        if self.position_side not in {"LONG", "SHORT", "BOTH"}:
            raise AttributionUnavailable("fill evidence has invalid position side")
        for value in (self.commission_amount, self.fee_price):
            if value is not None:
                _decimal_text(value)


@dataclass(frozen=True)
class FundingLeg:
    strategy_id: str
    position_side: str
    signed_quantity: Decimal

    def validate(self) -> None:
        _decimal_text(self.signed_quantity)
        if not self.strategy_id.strip() or self.position_side not in {"LONG", "SHORT"}:
            raise AttributionUnavailable("funding leg lacks exact signed-side ownership")
        if (
            (self.position_side == "LONG" and self.signed_quantity <= 0)
            or (self.position_side == "SHORT" and self.signed_quantity >= 0)
        ):
            raise AttributionUnavailable(
                "funding leg quantity must be signed consistently with LONG/SHORT"
            )


_ATTRIBUTABLE_COMPONENTS = {"TRADE_REALIZED_PNL", "COMMISSION", "FUNDING"}
_READINESS_COMPONENTS = _ATTRIBUTABLE_COMPONENTS | {"REALIZED_PNL"}


def _validate_original(original: JournalEvent, expected: set[str]) -> None:
    if original.event_type not in expected or original.event_type not in _ATTRIBUTABLE_COMPONENTS:
        raise AttributionUnavailable("journal event is not attributable economic activity")
    if not original.source_identity or not original.source_payload_hash:
        raise AttributionUnavailable("only immutable source-backed economics can be reclassified")
    if original.compensates_identity or original.reclassifies_identity:
        raise AttributionUnavailable("corrections and reclassifications cannot be reclassified")
    if original.postings != (
        Posting(
            "HOUSE", HOUSE_UNATTRIBUTED, original.event_type, original.amount,
            original.currency, original.asset,
        ),
    ):
        raise AttributionUnavailable(
            "original economics are not wholly in HOUSE/UNATTRIBUTED"
        )


def _reclassification(
    original: JournalEvent,
    exact_strategy_amounts: Iterable[tuple[str, Decimal]],
) -> JournalEvent:
    amounts = tuple(exact_strategy_amounts)
    if not amounts or any(not key.strip() for key, _ in amounts):
        raise AttributionUnavailable("attribution has no proven strategy owner")
    for _, amount in amounts:
        _decimal_text(amount)
    quantized = tuple(
        (key, amount.quantize(STRATEGY_QUANTUM, rounding=ROUND_DOWN))
        for key, amount in amounts
    )
    strategy_total = sum((amount for _, amount in quantized), Decimal("0"))
    rounding = original.amount - strategy_total
    if abs(rounding) >= STRATEGY_QUANTUM:
        raise AttributionUnavailable(
            "provable attribution residual is 0.001 or greater"
        )
    postings = (
        Posting(
            "HOUSE", HOUSE_UNATTRIBUTED, original.event_type, -original.amount,
            original.currency, original.asset,
        ),
        *(
            Posting(
                "STRATEGY", strategy_id, original.event_type, amount,
                original.currency, original.asset,
            )
            for strategy_id, amount in quantized
        ),
        *((Posting(
            "HOUSE", HOUSE_ROUNDING, "ROUNDING", rounding,
            original.currency, original.asset,
        ),) if rounding != 0 else ()),
    )
    return JournalEvent(
        idempotency_key=f"attribution:{original.idempotency_key}",
        event_type=original.event_type,
        currency=original.currency,
        asset=original.asset,
        amount=Decimal("0"),
        event_time_ms=original.event_time_ms,
        postings=postings,
        reclassifies_identity=original.idempotency_key,
    )


def attribute_fill(
    original: JournalEvent,
    *,
    venue_trade_id: str | None,
    evidence: FillEvidence | None,
) -> JournalEvent:
    """Attribute a trade/fee only through the exact venue trade identity."""
    _validate_original(original, {"TRADE_REALIZED_PNL", "COMMISSION"})
    if evidence is None or not venue_trade_id or venue_trade_id != evidence.venue_trade_id:
        raise AttributionUnavailable("exact venue trade identity does not prove an owner")
    if original.event_type == "COMMISSION":
        if evidence.commission_amount is None or not evidence.commission_asset:
            raise AttributionUnavailable("commission evidence is incomplete")
        if evidence.commission_currency != original.currency:
            raise AttributionUnavailable(
                "commission settlement currency does not match venue economics"
            )
        native_amount = evidence.commission_amount
        _decimal_text(native_amount)
        if native_amount < 0:
            raise AttributionUnavailable("commission evidence must retain native fee magnitude")
        if evidence.commission_asset == original.currency:
            expected = -native_amount
        else:
            if evidence.fee_price is None or not evidence.fee_price_source:
                raise AttributionUnavailable("non-settlement commission requires valuation evidence")
            if evidence.fee_price_at_ms != original.event_time_ms:
                raise AttributionUnavailable("fee valuation is not contemporaneous")
            if evidence.fee_price <= 0:
                raise AttributionUnavailable("fee valuation price must be positive")
            expected = -(native_amount * evidence.fee_price)
        if expected != original.amount:
            raise AttributionUnavailable("fee valuation does not equal venue economics exactly")
    return _reclassification(original, ((evidence.strategy_id, original.amount),))


def attribute_spot_economic_event(
    original: JournalEvent, *, strategy_id: str,
) -> JournalEvent:
    """Move an exact Spot realized/USDT-fee event to its proven lot owner."""
    _validate_original(original, {"TRADE_REALIZED_PNL", "COMMISSION"})
    return _reclassification(original, ((strategy_id, original.amount),))


def attribute_funding(
    original: JournalEvent,
    *,
    legs: Iterable[FundingLeg],
    funding_rate: Decimal,
) -> JournalEvent:
    """Attribute funding by exact signed legs and the venue's exact rate.

    Binance's signed income is the source amount.  For a complete isolated leg
    set, its implied common mark is solved exactly rather than inferred from an
    unrelated mark-price stream.
    """
    _validate_original(original, {"FUNDING"})
    materialized = tuple(legs)
    if not materialized:
        raise AttributionUnavailable("funding has no exact signed-leg evidence")
    _decimal_text(funding_rate)
    if funding_rate == 0:
        raise AttributionUnavailable("funding rate cannot prove a zero denominator")
    signed_total = Decimal("0")
    for leg in materialized:
        leg.validate()
        signed_total += leg.signed_quantity
    denominator = funding_rate * signed_total
    if denominator == 0:
        raise AttributionUnavailable("funding signed exposure has a zero denominator")
    implied_mark = -(original.amount / denominator)
    if not implied_mark.is_finite() or implied_mark <= 0:
        raise AttributionUnavailable("funding income implies an invalid common mark")
    per_strategy: dict[str, Decimal] = {}
    expected_total = Decimal("0")
    for leg in materialized:
        expected = -(leg.signed_quantity * implied_mark * funding_rate)
        expected_total += expected
        per_strategy[leg.strategy_id] = per_strategy.get(leg.strategy_id, Decimal("0")) + expected
    unexplained = original.amount - expected_total
    if abs(unexplained) >= STRATEGY_QUANTUM:
        raise AttributionUnavailable(
            "venue versus signed-leg funding difference is 0.001 or greater"
        )
    return _reclassification(original, tuple(per_strategy.items()))


def attribution_readiness(events: Iterable[JournalEvent]) -> AttributionReadiness:
    """Derive the later display blocker from immutable journal postings."""
    materialized = tuple(events)
    effective = validate_attribution_correction_topology(materialized)
    resolved = {
        event.reclassifies_identity
        for event in materialized
        if event.idempotency_key in effective
        and event.reclassifies_identity is not None
    }
    # Non-settlement commission evidence has both a native-asset movement and
    # its contemporaneous USDT valuation. Only the valued sibling moves into
    # strategy PnL; charging the native sibling too would count one fee twice.
    # An effective exact ``:fee_value`` attribution therefore resolves its
    # same-source ``:fee`` sibling for display readiness only.
    by_key = {event.idempotency_key: event for event in materialized}
    for valued_key in tuple(resolved):
        if valued_key is None or not valued_key.endswith(":fee_value"):
            continue
        valued = by_key.get(valued_key)
        native_key = valued_key[:-len("fee_value")] + "fee"
        native = by_key.get(native_key)
        if (
            valued is not None
            and native is not None
            and valued.idempotency_key in effective
            and native.idempotency_key in effective
            and valued.event_type == native.event_type == "COMMISSION"
            and valued.asset == "USDT"
            and native.asset != "USDT"
            and valued.source_identity == native.source_identity
            and valued.source_identity is not None
        ):
            resolved.add(native_key)
    unresolved_values: list[tuple[str, str, str, Decimal]] = []
    for event in materialized:
        if (
            event.idempotency_key not in effective
            or event.idempotency_key in resolved
            or not event.source_identity
            or event.event_type not in _READINESS_COMPONENTS
        ):
            continue
        for posting in event.postings:
            if (
                posting.account_scope == "HOUSE"
                and posting.account_key == HOUSE_UNATTRIBUTED
                and posting.amount != 0
            ):
                unresolved_values.append((
                    posting.component, posting.currency, posting.asset,
                    posting.amount,
                ))
    unresolved = tuple(
        sorted(unresolved_values, key=lambda value: (*value[:3], value[3]))
    )
    return AttributionReadiness(
        authoritative_display_eligible=not unresolved,
        block_reason=(
            None if not unresolved
            else "nonzero HOUSE/UNATTRIBUTED strategy economics"
        ),
        unattributed=unresolved,
    )
