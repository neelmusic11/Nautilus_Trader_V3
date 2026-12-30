"""Pure, versioned PF5.2 PnL projection calculator.

The calculator consumes already-verified journal and valuation evidence.  It
does not open a database connection, read ``live_trades``, contact a venue, or
mutate source facts.  Every financial value remains an exact ``Decimal`` until
the canonical API/export serializers render it as text.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from decimal import (
    ROUND_HALF_EVEN, Context, Decimal, DivisionByZero, Inexact, InvalidOperation,
    Overflow, Underflow, localcontext,
)
import hashlib
from itertools import accumulate, chain
import json
import re
from types import MappingProxyType
from typing import Mapping

CALCULATOR_ID = "nt-v4-pnl"
CALCULATOR_VERSION = "1.0.0"
CONTRACT_ID = "V4-PF5.2"
REPORTING_CURRENCY = "USDT"
_ACCOUNT_STALE_MS = 30_000

KNOWN = "KNOWN"
UNKNOWN = "UNKNOWN"
STALE = "STALE"

_PNL_COMPONENTS = frozenset(
    {
        "TRADE_REALIZED_PNL",
        "COMMISSION",
        "FUNDING",
        "REBATE",
        "CORRECTION",
    }
)
_METRIC_NAMES = (
    "realized_pnl",
    "unrealized_pnl",
    "gross_pnl",
    "fees",
    "funding",
    "rebates",
    "correction_pnl",
    "net_pnl",
    "basis",
    "valuation",
    "capital",
    "margin_used",
    "notional",
    "leverage",
    "drawdown",
    "max_drawdown",
    "drawdown_pct",
    "max_drawdown_pct",
    "return_pct",
)


def _require_decimal(value: Decimal, field: str) -> Decimal:
    if not isinstance(value, Decimal):
        raise TypeError(f"{field} must be Decimal")
    if not value.is_finite():
        raise ValueError(f"{field} must be finite")
    return value


def _require_text(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be non-empty text")
    return value


def _token_is(value: str, expected: str) -> bool:
    return type(value) is str and value.isascii() and value.upper() == expected


def _require_asset_code(value: str, field: str) -> None:
    if type(value) is not str or not value.isascii():
        raise ValueError(f"{field} must be ASCII text")
    _require_text(value, field)


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    value = _require_decimal(value, "value")
    if value == 0:
        return "0"
    return format(value, "f")


@dataclass(frozen=True)
class JournalFact:
    """One canonical, already-valued journal component."""

    identity: str
    economic_root: str
    strategy_id: str
    component: str
    amount: Decimal
    currency: str
    event_time_ms: int
    source_payload_hash: str
    generation: str
    attribution_state: str = "ATTRIBUTED"

    def __post_init__(self) -> None:
        _require_text(self.identity, "journal identity")
        _require_text(self.economic_root, "economic root")
        _require_text(self.strategy_id, "strategy id")
        _require_text(self.component, "journal component")
        _require_decimal(self.amount, "journal amount")
        _require_text(self.currency, "journal currency")
        _require_text(self.source_payload_hash, "source payload hash")
        _require_text(self.generation, "journal generation")
        if self.component not in _PNL_COMPONENTS and self.component not in {
            "OPENING_ALLOCATION",
            "CAPITAL_TRANSFER",
        }:
            raise ValueError(f"unsupported journal component: {self.component}")
        if type(self.event_time_ms) is not int or self.event_time_ms < 0:
            raise ValueError("event_time_ms must be a non-negative integer")


@dataclass(frozen=True)
class ValuationEvidence:
    """A signed/hashed mark or conversion observation."""

    asset: str
    quote_currency: str
    price: Decimal
    valuation_time_ms: int
    observed_time_ms: int
    source_identity: str
    payload_hash: str
    generation: str

    def __post_init__(self) -> None:
        _require_asset_code(self.asset, "valuation asset")
        _require_asset_code(self.quote_currency, "valuation quote currency")
        _require_decimal(self.price, "valuation price")
        _require_text(self.source_identity, "valuation source identity")
        _require_text(self.payload_hash, "valuation payload hash")
        _require_text(self.generation, "valuation generation")
        if self.price <= 0:
            raise ValueError("valuation price must be positive")
        if type(self.valuation_time_ms) is not int or self.valuation_time_ms < 0:
            raise ValueError("valuation_time_ms must be a non-negative integer")
        if type(self.observed_time_ms) is not int or self.observed_time_ms < 0:
            raise ValueError("observed_time_ms must be a non-negative integer")
        if self.observed_time_ms < self.valuation_time_ms:
            raise ValueError("valuation evidence cannot be observed before valuation")


@dataclass(frozen=True)
class PositionMark:
    """One open native position mark used for unrealized PnL and notional."""

    identity: str
    strategy_id: str
    instrument_id: str
    base_asset: str
    side: str
    quantity: Decimal
    entry_price: Decimal
    mark_price: Decimal
    quote_currency: str
    valuation: ValuationEvidence | None
    conversion: ValuationEvidence | None = None

    def __post_init__(self) -> None:
        _require_text(self.identity, "position identity")
        _require_text(self.strategy_id, "position strategy id")
        _require_text(self.instrument_id, "position instrument id")
        _require_asset_code(self.base_asset, "position base asset")
        _require_asset_code(self.quote_currency, "position quote currency")
        _require_decimal(self.quantity, "position quantity")
        _require_decimal(self.entry_price, "position entry price")
        _require_decimal(self.mark_price, "position mark price")
        if not (_token_is(self.side, "LONG") or _token_is(self.side, "SHORT")):
            raise ValueError("position side must be ASCII LONG or SHORT")
        if self.quantity <= 0:
            raise ValueError("position quantity must be positive")
        if self.entry_price < 0 or self.mark_price < 0:
            raise ValueError("position prices cannot be negative")
        # Incomplete observations are reportable, but cannot supply any value.
        if type(self.valuation) is ValuationEvidence:
            if self.valuation.asset.upper() != self.base_asset.upper():
                raise ValueError("valuation asset does not match position instrument")
            if self.valuation.quote_currency != self.quote_currency:
                raise ValueError("valuation quote does not match position quote")
            if self.mark_price != self.valuation.price:
                raise ValueError("mark price must match valuation evidence")
        if self.quote_currency.upper() == REPORTING_CURRENCY:
            if self.conversion is not None:
                raise ValueError("USDT position must not carry a conversion")
        elif type(self.conversion) is ValuationEvidence:
            if self.conversion.asset != self.quote_currency:
                raise ValueError("conversion asset must equal position quote")
            if self.conversion.quote_currency.upper() != REPORTING_CURRENCY:
                raise ValueError("conversion quote must be reporting currency")


@dataclass(frozen=True)
class CapitalSnapshot:
    opening_capital: Decimal
    current_capital: Decimal
    margin_used: Decimal | None
    as_of_ms: int
    source_identity: str
    payload_hash: str
    generation: str

    def __post_init__(self) -> None:
        _require_decimal(self.opening_capital, "opening capital")
        _require_decimal(self.current_capital, "current capital")
        if self.margin_used is not None:
            _require_decimal(self.margin_used, "margin used")
            if self.margin_used < 0:
                raise ValueError("margin used cannot be negative")
        _require_text(self.source_identity, "capital source identity")
        _require_text(self.payload_hash, "capital payload hash")
        _require_text(self.generation, "capital generation")
        if type(self.as_of_ms) is not int or self.as_of_ms < 0:
            raise ValueError("capital as_of_ms must be a non-negative integer")


@dataclass(frozen=True)
class CalculatorInput:
    as_of_ms: int
    journal_watermark: str
    source_generation: str
    journal_facts: tuple[JournalFact, ...] = ()
    positions: tuple[PositionMark, ...] = ()
    capital: CapitalSnapshot | None = None
    valuation_max_age_ms: int = 30_000

    def __post_init__(self) -> None:
        _require_text(self.journal_watermark, "journal watermark")
        _require_text(self.source_generation, "source generation")
        if type(self.as_of_ms) is not int or self.as_of_ms < 0:
            raise ValueError("as_of_ms must be a non-negative integer")
        if type(self.valuation_max_age_ms) is not int or self.valuation_max_age_ms < 0:
            raise ValueError("valuation_max_age_ms must be a non-negative integer")


@dataclass(frozen=True)
class Metric:
    value: Decimal | None
    state: str = KNOWN
    reason: str | None = None

    def __post_init__(self) -> None:
        if self.state not in {KNOWN, UNKNOWN, STALE}:
            raise ValueError(f"unsupported metric state: {self.state}")
        if self.state == KNOWN:
            if self.value is None:
                raise ValueError("known metric must carry a value")
            _require_decimal(self.value, "metric value")
            if self.reason is not None:
                raise ValueError("known metric cannot carry a reason")
        elif self.value is not None:
            raise ValueError("unknown metric cannot carry a value")
        elif not self.reason:
            raise ValueError("unknown metric must carry a reason")

    @property
    def known(self) -> bool:
        return self.state == KNOWN


@dataclass(frozen=True)
class PnLProjection:
    calculator_id: str
    calculator_version: str
    as_of_ms: int
    source_generation: str
    journal_watermark: str
    status: str
    metrics: Mapping[str, Metric]
    reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.status not in {"COMPLETE", "INCOMPLETE", "STALE"}:
            raise ValueError(f"unsupported projection status: {self.status}")
        if set(self.metrics) != set(_METRIC_NAMES):
            raise ValueError("projection metrics do not match the PF5.2 contract")
        object.__setattr__(self, "metrics", MappingProxyType(dict(self.metrics)))
        object.__setattr__(self, "reasons", tuple(dict.fromkeys(self.reasons)))


def _known(value: Decimal) -> Metric:
    return Metric(_require_decimal(value, "metric value"), KNOWN)


def _unknown(state: str, reason: str) -> Metric:
    return Metric(None, state, reason)


def _fact_key(fact: JournalFact) -> tuple:
    return (
        fact.identity,
        fact.economic_root,
        fact.strategy_id,
        fact.component,
        fact.amount,
        # _token_is checks exact types; equality alone can hide invalid
        # token evidence when a str-valued enum and plain text compare equal.
        (type(fact.currency), fact.currency),
        fact.event_time_ms,
        fact.source_payload_hash,
        fact.generation,
        (type(fact.attribution_state), fact.attribution_state),
    )


def _deduplicate_facts(facts: tuple[JournalFact, ...]) -> tuple[JournalFact, ...]:
    by_identity: dict[str, JournalFact] = {}
    for fact in facts:
        previous = by_identity.get(fact.identity)
        if previous is not None and _fact_key(previous) != _fact_key(fact):
            raise ValueError(f"conflicting journal identity: {fact.identity}")
        # Equal Decimals can carry different scales. Retain the coarsest
        # observed scale so input order cannot change API or export text.
        if previous is None or fact.amount.as_tuple().exponent > previous.amount.as_tuple().exponent:
            by_identity[fact.identity] = fact
    return tuple(
        sorted(
            by_identity.values(),
            key=lambda item: (
                item.event_time_ms,
                item.identity,
            ),
        )
    )


def _empty_metrics(state: str, reason: str) -> dict[str, Metric]:
    return {name: _unknown(state, reason) for name in _METRIC_NAMES}


def _position_values(
    item: PositionMark,
    *,
    as_of_ms: int,
    generation: str,
    max_age_ms: int,
) -> tuple[Decimal, Decimal, Decimal, str | None, str | None]:
    """Return basis, mark value, unrealized and optional state/reason."""
    valuation = item.valuation
    if type(valuation) is not ValuationEvidence:
        return Decimal(0), Decimal(0), Decimal(0), UNKNOWN, "valuation evidence is unavailable"
    if valuation.generation != generation:
        return (
            Decimal(0),
            Decimal(0),
            Decimal(0),
            UNKNOWN,
            "valuation generation mismatch",
        )
    if valuation.valuation_time_ms > as_of_ms:
        return (
            Decimal(0),
            Decimal(0),
            Decimal(0),
            UNKNOWN,
            "valuation is after projection as-of",
        )
    if as_of_ms - valuation.valuation_time_ms > max_age_ms:
        return Decimal(0), Decimal(0), Decimal(0), STALE, "valuation is stale"
    if valuation.observed_time_ms > as_of_ms:
        return (
            Decimal(0),
            Decimal(0),
            Decimal(0),
            UNKNOWN,
            "valuation observation is after projection as-of",
        )

    conversion_price = Decimal(1)
    if item.quote_currency.upper() != REPORTING_CURRENCY:
        conversion = item.conversion
        if type(conversion) is not ValuationEvidence:
            return (
                Decimal(0),
                Decimal(0),
                Decimal(0),
                UNKNOWN,
                "reporting-currency conversion is missing",
            )
        if conversion.generation != generation:
            return (
                Decimal(0),
                Decimal(0),
                Decimal(0),
                UNKNOWN,
                "conversion generation mismatch",
            )
        if conversion.valuation_time_ms > as_of_ms:
            return (
                Decimal(0),
                Decimal(0),
                Decimal(0),
                UNKNOWN,
                "conversion is after projection as-of",
            )
        if as_of_ms - conversion.valuation_time_ms > max_age_ms:
            return Decimal(0), Decimal(0), Decimal(0), STALE, "conversion is stale"
        if conversion.observed_time_ms > as_of_ms:
            return (
                Decimal(0),
                Decimal(0),
                Decimal(0),
                UNKNOWN,
                "conversion observation is after projection as-of",
            )
        conversion_price = conversion.price

    quantity = item.quantity
    basis = quantity * item.entry_price * conversion_price
    valuation_value = quantity * item.mark_price * conversion_price
    signed_quantity = quantity if item.side.upper() == "LONG" else -quantity
    unrealized = (
        (item.mark_price - item.entry_price) * signed_quantity * conversion_price
    )
    return basis, valuation_value, unrealized, None, None


def calculate(request: CalculatorInput) -> PnLProjection:
    """Build one deterministic projection from immutable evidence."""
    if type(request) is not CalculatorInput:
        raise TypeError("expected calculator evidence")
    for rows, kind in ((request.journal_facts, JournalFact), (request.positions, PositionMark)):
        if type(rows) is not tuple or any(type(row) is not kind for row in rows):
            raise TypeError(f"expected immutable {kind.__name__} evidence")
    with localcontext(_monetary_context()):
        return _calculate(request)


def _monetary_context() -> Context:
    # Three NUMERIC(38,18) factors, plus carry for a full inventory
    # and signed differences. Never silently round an amount.
    return Context(
        prec=160, rounding=ROUND_HALF_EVEN,
        Emin=-999_999, Emax=999_999, capitals=1, clamp=0, flags=[],
        traps=[Inexact, InvalidOperation, DivisionByZero, Overflow],
    )


def _ratio(numerator: Decimal, denominator: Decimal, *, percent: bool = False) -> Decimal:
    # Preserve v1's 28 significant digits and percentage display scale.
    boundary = Context(
        prec=28, rounding=ROUND_HALF_EVEN,
        Emin=-999_999, Emax=999_999, capitals=1, clamp=0, flags=[],
        traps=[InvalidOperation, DivisionByZero, Overflow, Underflow],
    )
    with localcontext(boundary):
        result = numerator / denominator
        return result * 100 if percent else result


def _calculate(request: CalculatorInput) -> PnLProjection:
    facts = _deduplicate_facts(tuple(request.journal_facts))
    if any(fact.event_time_ms > request.as_of_ms for fact in facts):
        raise ValueError("journal event is after projection as-of")
    # Positions are an inventory, not an event stream. Never net or replay a row.
    positions = sorted(request.positions, key=lambda item: item.identity)
    if len({position.identity for position in positions}) != len(positions):
        raise ValueError("duplicate position identity")
    metrics = _empty_metrics(UNKNOWN, "projection not calculated")
    reasons: list[str] = []

    attribution_unknown = [
        fact
        for fact in facts
        if not _token_is(fact.attribution_state, "ATTRIBUTED")
        and fact.component in _PNL_COMPONENTS
    ]
    wrong_currency = [
        fact
        for fact in facts
        if not _token_is(fact.currency, REPORTING_CURRENCY)
        and fact.component in _PNL_COMPONENTS
    ]
    generation_mismatch = [
        fact
        for fact in facts
        if fact.generation != request.source_generation
    ]
    if attribution_unknown:
        reasons.append("journal contains unattributed or conflicting financial facts")
    if wrong_currency:
        reasons.append("journal financial fact lacks reporting-currency valuation")
    if generation_mismatch:
        reasons.append("journal generation mismatch")

    component_totals = {component: Decimal(0) for component in _PNL_COMPONENTS}
    for fact in facts:
        if (
            fact.component in _PNL_COMPONENTS
            and not attribution_unknown
            and not wrong_currency
            and not generation_mismatch
        ):
            component_totals[fact.component] += fact.amount

    realized = component_totals["TRADE_REALIZED_PNL"]
    fees = component_totals["COMMISSION"]
    funding = component_totals["FUNDING"]
    rebates = component_totals["REBATE"]
    correction = component_totals["CORRECTION"]

    basis = Decimal(0)
    valuation = Decimal(0)
    unrealized = Decimal(0)
    notional = Decimal(0)
    valuation_states: list[tuple[str, str]] = []
    for position in positions:
        position_basis, position_value, position_unrealized, state, reason = (
            _position_values(
                position,
                as_of_ms=request.as_of_ms,
                generation=request.source_generation,
                max_age_ms=request.valuation_max_age_ms,
            )
        )
        if state is not None:
            valuation_states.append((state, reason or "valuation evidence unavailable"))
        basis += position_basis
        valuation += position_value
        unrealized += position_unrealized
        notional += position_value

    stale = any(state == STALE for state, _ in valuation_states)
    incomplete_valuation = bool(valuation_states) and not stale
    if stale:
        reasons.extend(reason for state, reason in valuation_states if state == STALE)
    elif incomplete_valuation:
        reasons.extend(reason for _, reason in valuation_states)

    financial_known = (
        not attribution_unknown and not wrong_currency and not generation_mismatch
    )
    valuation_known = not valuation_states
    if financial_known:
        metrics["realized_pnl"] = _known(realized)
        metrics["fees"] = _known(fees)
        metrics["funding"] = _known(funding)
        metrics["rebates"] = _known(rebates)
        metrics["correction_pnl"] = _known(correction)
    else:
        reason = reasons[0]
        for name in ("realized_pnl", "fees", "funding", "rebates", "correction_pnl"):
            metrics[name] = _unknown(UNKNOWN, reason)

    if valuation_known:
        metrics["basis"] = _known(basis)
        metrics["valuation"] = _known(valuation)
        metrics["unrealized_pnl"] = _known(unrealized)
        metrics["notional"] = _known(notional)
    else:
        state = STALE if stale else UNKNOWN
        reason = next(
            reason for item_state, reason in valuation_states if item_state == state
        )
        for name in ("basis", "valuation", "unrealized_pnl", "notional"):
            metrics[name] = _unknown(state, reason)

    pnl_known = financial_known and valuation_known
    if pnl_known:
        gross = realized + unrealized + correction
        net = gross + fees + funding + rebates
        metrics["gross_pnl"] = _known(gross)
        metrics["net_pnl"] = _known(net)
    else:
        state = STALE if stale else UNKNOWN
        reason = reasons[0] if reasons else "PnL inputs are incomplete"
        metrics["gross_pnl"] = _unknown(state, reason)
        metrics["net_pnl"] = _unknown(state, reason)

    capital = request.capital if type(request.capital) is CapitalSnapshot else None
    if capital is None:
        metrics["capital"] = _unknown(UNKNOWN, "capital evidence is unavailable")
        metrics["margin_used"] = _unknown(UNKNOWN, "margin evidence is unavailable")
    else:
        age = request.as_of_ms - capital.as_of_ms
        invalid = None
        if capital.generation != request.source_generation:
            invalid = _unknown(UNKNOWN, "capital generation mismatch")
        elif age < 0:
            invalid = _unknown(UNKNOWN, "capital snapshot is after projection as-of")
        elif age >= _ACCOUNT_STALE_MS:
            invalid = _unknown(STALE, "capital snapshot is stale")
            stale = True
        else:
            metrics["capital"] = _known(capital.current_capital)
            metrics["margin_used"] = (
                _known(capital.margin_used)
                if capital.margin_used is not None
                else _unknown(UNKNOWN, "margin evidence is unavailable")
            )
        if invalid is not None:
            assert invalid.reason is not None
            reasons.append(invalid.reason)
            metrics["capital"] = metrics["margin_used"] = invalid

    if (
        metrics["notional"].known
        and metrics["margin_used"].known
        and metrics["margin_used"].value is not None
        and metrics["margin_used"].value > 0
    ):
        metrics["leverage"] = _known(
            _ratio(metrics["notional"].value, metrics["margin_used"].value)
        )
    else:
        metrics["leverage"] = _unknown(
            STALE if STALE in (metrics["margin_used"].state, metrics["notional"].state) else UNKNOWN,
            "notional or positive margin evidence is unavailable",
        )

    # A transfer row alone cannot identify a paired internal movement or
    # provide the before/after equity needed for external-flow performance.
    unsupported_flow = any(
        fact.component == "CAPITAL_TRANSFER"
        or (
            fact.component == "OPENING_ALLOCATION"
            and (not _token_is(fact.attribution_state, "ATTRIBUTED")
                 or not _token_is(fact.currency, REPORTING_CURRENCY))
        )
        for fact in facts
    )
    if unsupported_flow:
        reasons.append("capital flow evidence is incomplete")

    if (
        not unsupported_flow
        and metrics["net_pnl"].known
        and capital is not None
        and metrics["capital"].known
    ):
        net = metrics["net_pnl"].value
        assert net is not None
        opening = capital.opening_capital
        peak = opening
        max_drawdown = Decimal(0)
        worst_loss, worst_peak = Decimal(0), Decimal(1)
        nonpositive = False
        changes = (fact.amount for fact in facts if fact.component in _PNL_COMPONENTS)
        # Compare each loss with its own peak. The terminal observation
        # includes unrealized PnL and can itself be the deepest drawdown.
        for equity in chain(accumulate(changes, initial=opening), (opening + net,)):
            nonpositive = nonpositive or equity <= 0
            peak = max(peak, equity)
            current_drawdown = equity - peak
            max_drawdown = min(max_drawdown, current_drawdown)
            if current_drawdown < 0 and not nonpositive:
                # A cross-product may require twice the money precision.
                with localcontext() as comparison:
                    comparison.prec *= 2
                    if current_drawdown * worst_peak < worst_loss * peak:
                        worst_loss, worst_peak = current_drawdown, peak
        metrics["drawdown"] = _known(current_drawdown)
        metrics["max_drawdown"] = _known(max_drawdown)
        if nonpositive:
            reason = "nonpositive replay equity; percentage performance unavailable"
            reasons.append(reason)
            for name in ("drawdown_pct", "max_drawdown_pct", "return_pct"):
                metrics[name] = _unknown(UNKNOWN, reason)
        else:
            metrics["drawdown_pct"] = _known(_ratio(current_drawdown, peak, percent=True))
            metrics["max_drawdown_pct"] = _known(_ratio(worst_loss, worst_peak, percent=True))
            metrics["return_pct"] = _known(_ratio(net, opening, percent=True))
    else:
        reason = reasons[0] if reasons else "performance inputs are unavailable"
        for name in (
            "drawdown",
            "max_drawdown",
            "drawdown_pct",
            "max_drawdown_pct",
            "return_pct",
        ):
            metrics[name] = _unknown(STALE if stale else UNKNOWN, reason)

    if stale:
        status = "STALE"
    elif reasons or any(not metric.known for metric in metrics.values()):
        status = "INCOMPLETE"
    else:
        status = "COMPLETE"
    return PnLProjection(
        calculator_id=CALCULATOR_ID,
        calculator_version=CALCULATOR_VERSION,
        as_of_ms=request.as_of_ms,
        source_generation=request.source_generation,
        journal_watermark=request.journal_watermark,
        status=status,
        metrics=metrics,
        reasons=tuple(reasons),
    )


@dataclass(frozen=True)
class AdmissionValues:
    """Same-cut comparison values, not evidence of completeness or authority."""

    strategy_id: str
    projection: PnLProjection
    values: Mapping[str, str]


def calculate_admission_values(request: CalculatorInput, *, strategy_id: str) -> AdmissionValues:
    """Project a supplied strategy inventory once; never create a PF5.3 proof."""
    if type(request) is not CalculatorInput or type(strategy_id) is not str:
        raise TypeError("expected calculator input and exact strategy text")
    _require_text(strategy_id, "expected strategy")
    for rows, kind in ((request.journal_facts, JournalFact), (request.positions, PositionMark)):
        if type(rows) is not tuple or not rows:
            raise ValueError("comparison requires immutable journal and marked inventory")
        if any(type(row) is not kind or type(row.strategy_id) is not str
               or row.strategy_id != strategy_id for row in rows):
            raise ValueError("comparison requires one strategy")

    report = calculate(request)
    if report.status != "COMPLETE":
        raise ValueError("comparison requires a complete projection")
    values = {}
    for name in ("capital", "margin_used", "realized_pnl", "unrealized_pnl", "net_pnl"):
        value = report.metrics[name].value
        if value is None:
            raise ValueError("comparison requires known values")
        values[name] = _decimal_text(value)
        if name == "unrealized_pnl":
            # §7.2: use the signed aggregate, not a sum of per-leg losses.
            values["negative_upnl"] = values[name] if value < 0 else "0"
    return AdmissionValues(strategy_id, report, MappingProxyType(values))


def projection_to_api(projection: PnLProjection) -> dict:
    """Return the canonical JSON-safe payload used by API consumers."""
    return {
        "contract": CONTRACT_ID,
        "calculator": {
            "id": projection.calculator_id,
            "version": projection.calculator_version,
        },
        "reporting_currency": REPORTING_CURRENCY,
        "as_of_ms": projection.as_of_ms,
        "status": projection.status,
        "source": {
            "journal_watermark": projection.journal_watermark,
            "source_generation": projection.source_generation,
            "read_only": True,
        },
        "metrics": {
            name: {
                "value": _decimal_text(metric.value),
                "state": metric.state,
                "reason": metric.reason,
            }
            for name, metric in projection.metrics.items()
        },
        "reasons": list(projection.reasons),
    }


def projection_to_export_rows(projection: PnLProjection) -> tuple[dict, ...]:
    """Return export rows derived from exactly the API projection values."""
    api = projection_to_api(projection)
    return tuple(
        {
            "contract": api["contract"],
            "calculator_id": api["calculator"]["id"],
            "calculator_version": api["calculator"]["version"],
            "reporting_currency": api["reporting_currency"],
            "as_of_ms": api["as_of_ms"],
            "status": api["status"],
            "metric": name,
            "value": metric["value"],
            "state": metric["state"],
            "reason": metric["reason"],
        }
        for name, metric in api["metrics"].items()
    )


@dataclass(frozen=True)
class PerformanceEpoch:
    scope_id: str
    epoch_id: str
    source_generation: str
    journal_watermark: str
    started_ms: int
    reference_equity: Decimal


@dataclass(frozen=True)
class EquityCut:
    epoch: PerformanceEpoch
    cut_id: str
    at_ms: int
    valuation_ms: int
    kind: str
    before: Decimal
    flow: Decimal
    after: Decimal


@dataclass(frozen=True)
class MarkedPerformance:
    epoch: PerformanceEpoch
    as_of_ms: int
    status: str
    breach_cut: str | None = None
    index: Decimal | None = None
    high_water: Decimal | None = None
    return_pct: Decimal | None = None
    drawdown_pct: Decimal | None = None
    drawdown: Decimal | None = None
    max_drawdown_pct: Decimal | None = None
    max_drawdown: Decimal | None = None
    method: str = "nt-v4-marked-equity/1"


def _money(value: Decimal) -> bool:
    return (
        type(value) is Decimal and value.is_finite()
        and -18 <= value.as_tuple().exponent <= 19
        and value.copy_abs() < Decimal("1e20")
    )


def _report_ratio(numerator: Decimal, denominator: Decimal) -> Decimal:
    # No intermediate division. Round the final 18-place coefficient once,
    # using the exact remainder even for a repeating ratio just off a tie.
    units, remainder = divmod(numerator.copy_abs() * Decimal("1e18"), denominator)
    if 2 * remainder > denominator or (2 * remainder == denominator and units % 2):
        units += 1
    if units >= Decimal("1e38"):
        raise ValueError("performance outside reporting range")
    return units.scaleb(-18).copy_sign(numerator) if units else Decimal(0)


def _identifier(value: str) -> bool:
    return type(value) is str and value.strip() == value != ""


def _valid_epoch(epoch: PerformanceEpoch) -> bool:
    return (
        type(epoch) is PerformanceEpoch
        and all(_identifier(v) for v in (
            epoch.scope_id, epoch.epoch_id, epoch.source_generation, epoch.journal_watermark,
        ))
        and type(epoch.started_ms) is int and epoch.started_ms >= 0
        and _money(epoch.reference_equity) and epoch.reference_equity > 0
    )


def _check_series(epoch, as_of_ms, expected_ids, cuts, complete):
    if not (
        complete is True and _valid_epoch(epoch)
        and type(as_of_ms) is int and as_of_ms > epoch.started_ms
        and type(cuts) is tuple and 1 <= len(cuts) <= 128
        and type(expected_ids) is tuple and len(expected_ids) == len(cuts)
        and all(_identifier(key) for key in expected_ids)
        and len(set(expected_ids)) == len(expected_ids)
    ):
        raise ValueError("incomplete marked-equity inventory")
    previous = epoch.started_ms
    for key, cut in zip(expected_ids, cuts, strict=True):
        if not (
            type(cut) is EquityCut and _valid_epoch(cut.epoch) and cut.epoch == epoch
            and _identifier(cut.cut_id) and cut.cut_id == key
            and type(cut.at_ms) is int and previous < cut.at_ms <= as_of_ms
            and type(cut.valuation_ms) is int and previous < cut.valuation_ms
            and 0 <= cut.at_ms - cut.valuation_ms < _ACCOUNT_STALE_MS
            and all(_money(v) for v in (cut.before, cut.flow, cut.after))
            and type(cut.kind) is str and cut.kind == ("MARK" if not cut.flow else "EXTERNAL")
            and cut.before + cut.flow == cut.after
        ):
            raise ValueError("invalid marked-equity observation")
        previous = cut.at_ms
    if previous != as_of_ms or cuts[-1].kind != "MARK":
        raise ValueError("terminal mark required")


def segmented_performance(
    *, epoch: PerformanceEpoch, as_of_ms: int, expected_ids: tuple[str, ...],
    cuts: tuple[EquityCut, ...], complete: bool,
) -> MarkedPerformance:
    """Calculate §7.6 from complete, independently attested USDT observations.

    Upstream supplies ordered coverage (including peaks and loss crossings)
    and classifies every flow at this scope. Invalid evidence raises ValueError;
    it is neither a loss nor permission to fall back to a nominal return.
    """
    # At most 128 factors of 38 digits. Even comparing two drawdown
    # ratios takes at most four such products plus scaling and carry.
    # Context() inherits unspecified settings from mutable DefaultContext.
    arithmetic = Context(
        prec=4 * 128 * 38 + 128, rounding=ROUND_HALF_EVEN,
        Emin=-99_999, Emax=99_999, capitals=1, clamp=0, flags=[],
        traps=[Inexact, InvalidOperation, DivisionByZero, Overflow],
    )
    with localcontext(arithmetic):
        _check_series(epoch, as_of_ms, expected_ids, cuts, complete)
        reference = previous = epoch.reference_equity
        n = d = peak_n = peak_d = Decimal(1)
        worst_amount = worst_pct = (Decimal(0), Decimal(1))
        for cut in cuts:
            if cut.before <= 0 or cut.after <= 0:
                return MarkedPerformance(epoch, as_of_ms, "CAPITAL_LOSS", cut.cut_id)
            n *= cut.before
            d *= previous
            previous = cut.after
            if n * peak_d > peak_n * d:
                peak_n, peak_d = n, d
            delta = n * peak_d - peak_n * d
            amount = (reference * delta, d * peak_d)
            pct = (100 * delta, d * peak_n)
            if amount[0] * worst_amount[1] < worst_amount[0] * amount[1]:
                worst_amount = amount
            if pct[0] * worst_pct[1] < worst_pct[0] * pct[1]:
                worst_pct = pct
        index = _report_ratio(n, d)
        if not index:
            raise ValueError("positive index below reporting range")
        return MarkedPerformance(
            epoch, as_of_ms, "COMPLETE", index=index, high_water=_report_ratio(peak_n, peak_d),
            return_pct=_report_ratio(100 * (n - d), d),
            drawdown_pct=_report_ratio(*pct), drawdown=_report_ratio(*amount),
            max_drawdown_pct=_report_ratio(*worst_pct), max_drawdown=_report_ratio(*worst_amount),
        )


@dataclass(frozen=True)
class PolicyCut:
    """Independent pins for one synthetic account, execution identity and policy cut."""

    account_uid: str
    accounting_epoch: str
    strategy_id: str
    execution_identity_sha256: str
    journal_root_sha256: str
    source_generation: str
    journal_watermark: str
    as_of_ms: int
    policy_revision: str
    policy_sha256: str
    checkpoint_sha256: str


@dataclass(frozen=True)
class EntitlementCheckpoint:
    """Externally verified entitlement and approved maximum, in USDT."""

    cut: PolicyCut
    raw_entitlement: Decimal
    hard_capital_maximum: Decimal
    complete: bool


@dataclass(frozen=True)
class PolicyEquity:
    """Policy side only: neither usable collateral nor a decision to trade."""

    checkpoint: EntitlementCheckpoint
    negative_upnl: Decimal
    c_policy: Decimal
    e_policy: Decimal
    method: str = "nt-v4-policy-equity/1"


def _pin_record(value: object, schema: type) -> bool:
    """Check an exact diagnostic record before reading any of its fields."""
    if type(value) is not schema:
        return False
    data = vars(value)
    if (
        type(data) is not dict or any(type(key) is not str for key in data)
        or data.keys() != {field.name for field in fields(schema)}
    ):
        raise ValueError("invalid pin record fields")
    return True


def _valid_policy_cut(cut: PolicyCut) -> bool:
    return (
        _pin_record(cut, PolicyCut)
        and type(cut.as_of_ms) is int and cut.as_of_ms >= 0
        and all(_identifier(s) and s.isprintable() for s in (
            cut.account_uid, cut.accounting_epoch, cut.strategy_id,
            cut.source_generation, cut.journal_watermark, cut.policy_revision,
        ))
        and all(
            type(s) is str and s != "0" * 64 and re.fullmatch("[a-f0-9]{64}", s)
            for s in (
                cut.execution_identity_sha256, cut.journal_root_sha256,
                cut.policy_sha256, cut.checkpoint_sha256,
            )
        )
    )


def calculate_policy_equity(
    request: CalculatorInput, *, expected: PolicyCut, checkpoint: EntitlementCheckpoint,
) -> PolicyEquity:
    """Evaluate only the first two §7.2.1 bounds at the exact supplied cut.

    The caller authenticates both the checkpoint and the enclosing calculator
    evidence. Missing or inconsistent input is unavailable, never a zero limit.
    """
    if not (
        _valid_policy_cut(expected)
        and _pin_record(checkpoint, EntitlementCheckpoint) and _valid_policy_cut(checkpoint.cut)
        and checkpoint.cut == expected
        and _pin_record(request, CalculatorInput)
        and type(request.source_generation) is str
        and request.source_generation == expected.source_generation
        and type(request.journal_watermark) is str
        and request.journal_watermark == expected.journal_watermark
        and request.as_of_ms == expected.as_of_ms
    ):
        raise ValueError("policy evidence binding mismatch")
    if not (
        checkpoint.complete is True and _money(checkpoint.raw_entitlement)
        and _money(checkpoint.hard_capital_maximum) and checkpoint.hard_capital_maximum >= 0
    ):
        raise ValueError("invalid or incomplete entitlement checkpoint")

    # Check original rows before an equal replay can be deduplicated.
    def same_generation(row, kind):
        return (_pin_record(row, kind) and type(row.generation) is str
                and row.generation == expected.source_generation)

    if not (
        same_generation(request.capital, CapitalSnapshot)
        and type(request.journal_facts) is tuple
        and all(same_generation(f, JournalFact) for f in request.journal_facts)
        and type(request.positions) is tuple
        and all(
            _pin_record(p, PositionMark) and same_generation(p.valuation, ValuationEvidence)
            and (p.conversion is None or same_generation(p.conversion, ValuationEvidence))
            for p in request.positions
        )
    ):
        raise ValueError("policy source generation mismatch")
    # One instrument cannot have two different marks at a single cut.
    marks = {}
    conversions = {}
    for leg in request.positions:
        if not (
            _gross_id(leg.identity) and _gross_id(leg.instrument_id) and _gross_id(leg.base_asset)
            and type(leg.entry_price) is Decimal and leg.entry_price > 0
            and all(
                _gross_id(item.asset) and _gross_id(item.quote_currency)
                and _gross_id(item.source_identity) and _gross_id(item.payload_hash)
                for item in (leg.valuation, leg.conversion) if item is not None
            )
        ):
            raise ValueError("invalid policy position or valuation")
        if marks.setdefault(leg.instrument_id, leg.valuation) != leg.valuation:
            raise ValueError("conflicting instrument marks")
        fx = leg.conversion
        if fx is not None and conversions.setdefault(leg.quote_currency.upper(), fx) != fx:
            raise ValueError("conflicting conversion evidence")

    try:
        view = calculate_admission_values(request, strategy_id=expected.strategy_id)
        loss = Decimal(view.values["negative_upnl"])
        zero = Decimal(0)
        capital = max(zero, min(checkpoint.raw_entitlement, checkpoint.hard_capital_maximum))
        with localcontext(_monetary_context()):
            equity = max(zero, capital + loss)
    except ArithmeticError as exc:
        raise ValueError("inexact ceiling replay") from exc
    return PolicyEquity(checkpoint, loss, capital, equity)


@dataclass(frozen=True)
class NormalizedCollateral:
    """Pre-normalized inclusive USDT ceiling, not a venue field mapping."""

    cut: PolicyCut
    observed_ms: int
    currency: str
    ceiling: Decimal
    includes_unrealized: bool
    treasury_reconciled: bool
    liabilities_covered: bool
    margin_covered: bool
    holds_covered: bool
    eligibility_covered: bool
    suspense_resolved: bool
    conversions_complete: bool
    pending_orders_complete: bool
    conflict_free: bool
    complete: bool


@dataclass(frozen=True)
class GrossLimits:
    checkpoint: EntitlementCheckpoint
    hard_gross_maximum: Decimal
    leverage_maximum: Decimal


@dataclass(frozen=True)
class CapitalCeilings:
    """Fixed-cut arithmetic only. Neither headroom nor an admission decision."""

    policy: PolicyEquity
    collateral: NormalizedCollateral
    limits: GrossLimits
    collateral_sha256: str
    limits_sha256: str
    e_admit: Decimal
    gross_ceiling: Decimal
    method: str = "nt-v4-capital-ceilings/1"


@dataclass(frozen=True)
class PendingIncrease:
    """Remaining exposure increase at a supplied conservative USDT price."""

    client_id: str
    native_id: str | None
    instrument_id: str
    remaining: Decimal
    price_usdt: Decimal
    conservative: bool
    observed_ms: int
    generation: str
    source_ref: str


@dataclass(frozen=True)
class GrossInventory:
    cut: PolicyCut
    positions: tuple[PositionMark, ...]
    valuation_max_age_ms: int
    pending: tuple[PendingIncrease, ...]
    proposed_client_id: str
    complete: bool


@dataclass(frozen=True)
class GrossExposure:
    """An arithmetic comparison only, never an admission or sizing decision."""

    ceilings: CapitalCeilings
    inventory_sha256: str
    open_gross: Decimal
    pending_gross: Decimal
    gross_after: Decimal
    within_ceiling: bool
    method: str = "nt-v4-gross-exposure/1"


def _pin_value(value: object) -> str | dict:
    """Encode exact Decimal text and complete, class-declared pin records."""
    if type(value) is Decimal:
        return format(value, "f")
    schema = type(value)
    if schema not in (
        PolicyCut, EntitlementCheckpoint, NormalizedCollateral, GrossLimits,
        GrossInventory, PositionMark, ValuationEvidence, PendingIncrease,
    ):
        raise ValueError("unexpected pin record")
    # Never let instance metadata select which fields enter the digest.
    _pin_record(value, schema)
    return vars(value).copy()


def _check_ceiling_pin(
    kind: str, record: NormalizedCollateral | GrossLimits | GrossInventory, expected: str,
) -> None:
    # Only validated, exact dataclasses. Never round to a reporting scale.
    raw = json.dumps(
        {"schema": f"nt-v4-{kind}/1", "record": record},
        sort_keys=True, separators=(",", ":"), default=_pin_value,
    )
    if (
        type(expected) is not str or expected == "0" * 64
        or hashlib.sha256(raw.encode("ascii")).hexdigest() != expected
    ):
        raise ValueError("ceiling evidence pin mismatch")


def calculate_capital_ceilings(
    request: CalculatorInput, *, expected: PolicyCut, collateral: NormalizedCollateral,
    limits: GrossLimits, expected_collateral_sha256: str, expected_limits_sha256: str,
) -> CapitalCeilings:
    """Compare independently pinned synthetic ceilings at one observation cut."""
    if not (
        _valid_policy_cut(expected)
        and _pin_record(collateral, NormalizedCollateral)
        and _valid_policy_cut(collateral.cut) and collateral.cut == expected
        and type(collateral.observed_ms) is int and collateral.observed_ms >= 0
        and 0 <= expected.as_of_ms - collateral.observed_ms < _ACCOUNT_STALE_MS
        and type(collateral.currency) is str and collateral.currency == REPORTING_CURRENCY
        and _money(collateral.ceiling) and collateral.ceiling >= 0
        and all(flag is True for flag in (
            collateral.includes_unrealized, collateral.treasury_reconciled,
            collateral.liabilities_covered, collateral.margin_covered,
            collateral.holds_covered, collateral.eligibility_covered,
            collateral.suspense_resolved, collateral.conversions_complete,
            collateral.pending_orders_complete, collateral.conflict_free,
            collateral.complete,
        ))
    ):
        raise ValueError("invalid or incomplete normalized collateral")
    if not (
        _pin_record(limits, GrossLimits)
        and _money(limits.hard_gross_maximum) and limits.hard_gross_maximum >= 0
        and _money(limits.leverage_maximum) and limits.leverage_maximum >= 0
    ):
        raise ValueError("invalid gross limits")
    _check_ceiling_pin("collateral", collateral, expected_collateral_sha256)
    try:
        policy = calculate_policy_equity(request, expected=expected, checkpoint=limits.checkpoint)
        _check_ceiling_pin("gross-limits", limits, expected_limits_sha256)
        # Collateral already reflects U. Never apply the policy loss to it again.
        equity = min(policy.e_policy, collateral.ceiling)
        with localcontext(_monetary_context()):
            gross = min(limits.hard_gross_maximum, limits.leverage_maximum * equity)
    except ArithmeticError as exc:
        raise ValueError("inexact ceiling replay") from exc
    return CapitalCeilings(
        policy, collateral, limits, expected_collateral_sha256, expected_limits_sha256,
        equity, gross,
    )


def _gross_id(value: str) -> bool:
    return _identifier(value) and value.isprintable()


def _pending_gross(inventory: GrossInventory) -> Decimal:
    unique: dict[str, PendingIncrease] = {}
    native_clients: dict[str, str] = {}
    for row in inventory.pending:
        if not (
            _pin_record(row, PendingIncrease) and row.conservative is True
            and _gross_id(row.client_id) and _gross_id(row.instrument_id)
            and _gross_id(row.source_ref)
            and (row.native_id is None or _gross_id(row.native_id))
            and type(row.generation) is str and row.generation == inventory.cut.source_generation
            and type(row.observed_ms) is int and row.observed_ms >= 0
            and 0 <= inventory.cut.as_of_ms - row.observed_ms < _ACCOUNT_STALE_MS
            and _money(row.remaining) and row.remaining > 0
            and _money(row.price_usdt) and row.price_usdt > 0
        ):
            raise ValueError("invalid pending increase")
        if unique.setdefault(row.client_id, row) != row:
            raise ValueError("conflicting client order evidence")
        if row.native_id is not None:
            if native_clients.setdefault(row.native_id, row.client_id) != row.client_id:
                raise ValueError("conflicting native order evidence")
    proposal = unique.get(inventory.proposed_client_id)
    if proposal is None or proposal.native_id is not None:
        raise ValueError("missing or already assigned proposal")
    return sum((row.remaining * row.price_usdt for row in unique.values()), Decimal(0))


def calculate_gross_exposure(
    request: CalculatorInput, *, expected: PolicyCut, collateral: NormalizedCollateral,
    limits: GrossLimits, expected_collateral_sha256: str, expected_limits_sha256: str,
    pending: tuple[PendingIncrease, ...], proposed_client_id: str,
    inventory_complete: bool, expected_exposure_sha256: str,
) -> GrossExposure:
    """Compare a pinned linear USDT inventory including one proposed increase."""
    if not (
        inventory_complete is True and type(pending) is tuple and _gross_id(proposed_client_id)
        and _pin_record(request, CalculatorInput) and type(request.positions) is tuple
        and request.positions and all(
            _pin_record(p, PositionMark) and p.quote_currency == REPORTING_CURRENCY and p.conversion is None
            and all(_money(v) and v > 0 for v in (p.quantity, p.entry_price, p.mark_price))
            and _pin_record(p.valuation, ValuationEvidence) and _money(p.valuation.price)
            and 0 <= request.as_of_ms - p.valuation.valuation_time_ms < _ACCOUNT_STALE_MS
            for p in request.positions
        )
    ):
        raise ValueError("invalid or incomplete gross inventory")
    ceilings = calculate_capital_ceilings(
        request, expected=expected, collateral=collateral, limits=limits,
        expected_collateral_sha256=expected_collateral_sha256,
        expected_limits_sha256=expected_limits_sha256,
    )
    inventory = GrossInventory(
        expected, request.positions, request.valuation_max_age_ms, pending,
        proposed_client_id, inventory_complete,
    )
    # Reuse v1 unsigned notional on the same immutable input; never net opposing legs.
    open_gross = calculate(request).metrics["notional"].value
    if open_gross is None:
        raise ValueError("unknown open gross")
    with localcontext(_monetary_context()):
        pending_gross = _pending_gross(inventory)
        gross_after = open_gross + pending_gross
    _check_ceiling_pin("gross-exposure", inventory, expected_exposure_sha256)
    return GrossExposure(
        ceilings, expected_exposure_sha256, open_gross, pending_gross,
        gross_after, gross_after <= ceilings.gross_ceiling,
    )


__all__ = [
    "PendingIncrease",
    "GrossInventory",
    "GrossExposure",
    "calculate_gross_exposure",
    "NormalizedCollateral",
    "GrossLimits",
    "CapitalCeilings",
    "calculate_capital_ceilings",
    "PolicyCut",
    "EntitlementCheckpoint",
    "PolicyEquity",
    "calculate_policy_equity",
    "EquityCut",
    "MarkedPerformance",
    "PerformanceEpoch",
    "segmented_performance",
    "CALCULATOR_ID",
    "CALCULATOR_VERSION",
    "CONTRACT_ID",
    "REPORTING_CURRENCY",
    "CapitalSnapshot",
    "CalculatorInput",
    "JournalFact",
    "Metric",
    "PnLProjection",
    "PositionMark",
    "ValuationEvidence",
    "calculate",
    "projection_to_api",
    "projection_to_export_rows",
]
