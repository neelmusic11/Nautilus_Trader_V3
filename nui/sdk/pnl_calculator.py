"""Pure, versioned PF5.2 PnL projection calculator.

The calculator consumes already-verified journal and valuation evidence.  It
does not open a database connection, read ``live_trades``, contact a venue, or
mutate source facts.  Every financial value remains an exact ``Decimal`` until
the canonical API/export serializers render it as text.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Mapping

CALCULATOR_ID = "nt-v4-pnl"
CALCULATOR_VERSION = "1.0.0"
CONTRACT_ID = "V4-PF5.2"
REPORTING_CURRENCY = "USDT"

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
        _require_text(self.asset, "valuation asset")
        _require_text(self.quote_currency, "valuation quote currency")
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
    valuation: ValuationEvidence
    conversion: ValuationEvidence | None = None

    def __post_init__(self) -> None:
        _require_text(self.identity, "position identity")
        _require_text(self.strategy_id, "position strategy id")
        _require_text(self.instrument_id, "position instrument id")
        _require_text(self.base_asset, "position base asset")
        _require_text(self.quote_currency, "position quote currency")
        _require_decimal(self.quantity, "position quantity")
        _require_decimal(self.entry_price, "position entry price")
        _require_decimal(self.mark_price, "position mark price")
        if self.side.upper() not in {"LONG", "SHORT"}:
            raise ValueError("position side must be LONG or SHORT")
        if self.quantity <= 0:
            raise ValueError("position quantity must be positive")
        if self.entry_price < 0 or self.mark_price < 0:
            raise ValueError("position prices cannot be negative")
        if self.valuation.asset.upper() != self.base_asset.upper():
            raise ValueError("valuation asset does not match position instrument")
        if self.valuation.quote_currency != self.quote_currency:
            raise ValueError("valuation quote does not match position quote")
        if self.mark_price != self.valuation.price:
            raise ValueError("mark price must match valuation evidence")
        if self.quote_currency.upper() == REPORTING_CURRENCY:
            if self.conversion is not None:
                raise ValueError("USDT position must not carry a conversion")
        elif self.conversion is None:
            # The calculator will classify a missing conversion as incomplete;
            # construction remains possible so evidence can be reported.
            return
        else:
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
        fact.currency,
        fact.event_time_ms,
        fact.source_payload_hash,
        fact.generation,
        fact.attribution_state,
    )


def _deduplicate_facts(facts: tuple[JournalFact, ...]) -> tuple[JournalFact, ...]:
    by_identity: dict[str, JournalFact] = {}
    for fact in facts:
        previous = by_identity.get(fact.identity)
        if previous is not None and _fact_key(previous) != _fact_key(fact):
            raise ValueError(f"conflicting journal identity: {fact.identity}")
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
        if conversion is None:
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
    facts = _deduplicate_facts(tuple(request.journal_facts))
    metrics = _empty_metrics(UNKNOWN, "projection not calculated")
    reasons: list[str] = []

    attribution_unknown = [
        fact
        for fact in facts
        if fact.attribution_state.upper() != "ATTRIBUTED"
        and fact.component in _PNL_COMPONENTS
    ]
    wrong_currency = [
        fact
        for fact in facts
        if fact.currency.upper() != REPORTING_CURRENCY
        and fact.component in _PNL_COMPONENTS
    ]
    generation_mismatch = [
        fact
        for fact in facts
        if fact.generation != request.source_generation
        and fact.component in _PNL_COMPONENTS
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
    for position in sorted(request.positions, key=lambda item: item.identity):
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

    capital = request.capital
    if capital is not None:
        if capital.generation != request.source_generation:
            reasons.append("capital generation mismatch")
            metrics["capital"] = _unknown(UNKNOWN, "capital generation mismatch")
            metrics["margin_used"] = _unknown(UNKNOWN, "capital generation mismatch")
        else:
            metrics["capital"] = _known(capital.current_capital)
            metrics["margin_used"] = (
                _known(capital.margin_used)
                if capital.margin_used is not None
                else _unknown(UNKNOWN, "margin evidence is unavailable")
            )
    else:
        metrics["capital"] = _unknown(UNKNOWN, "capital evidence is unavailable")
        metrics["margin_used"] = _unknown(UNKNOWN, "margin evidence is unavailable")

    if (
        metrics["notional"].known
        and metrics["margin_used"].known
        and metrics["margin_used"].value is not None
        and metrics["margin_used"].value > 0
    ):
        metrics["leverage"] = _known(
            metrics["notional"].value / metrics["margin_used"].value
        )
    else:
        metrics["leverage"] = _unknown(
            UNKNOWN, "notional or positive margin evidence is unavailable"
        )

    if (
        metrics["net_pnl"].known
        and capital is not None
        and capital.generation == request.source_generation
    ):
        net = metrics["net_pnl"].value
        assert net is not None
        equity = capital.opening_capital
        peak = equity
        max_drawdown = Decimal(0)
        current_drawdown = Decimal(0)
        for fact in facts:
            if fact.component not in _PNL_COMPONENTS:
                continue
            equity += fact.amount
            peak = max(peak, equity)
            current_drawdown = equity - peak
            max_drawdown = min(max_drawdown, current_drawdown)
        current_drawdown = (
            capital.opening_capital + net - max(peak, capital.opening_capital + net)
        )
        metrics["drawdown"] = _known(current_drawdown)
        metrics["max_drawdown"] = _known(max_drawdown)
        if peak != 0:
            metrics["drawdown_pct"] = _known(current_drawdown / peak * Decimal(100))
            metrics["max_drawdown_pct"] = _known(max_drawdown / peak * Decimal(100))
        else:
            metrics["drawdown_pct"] = _unknown(UNKNOWN, "drawdown denominator is zero")
            metrics["max_drawdown_pct"] = _unknown(
                UNKNOWN, "drawdown denominator is zero"
            )
        if capital.opening_capital != 0:
            metrics["return_pct"] = _known(net / capital.opening_capital * Decimal(100))
        else:
            metrics["return_pct"] = _unknown(UNKNOWN, "return denominator is zero")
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


__all__ = [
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
