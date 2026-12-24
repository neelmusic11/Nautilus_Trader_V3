"""Exact, deterministic Phase-2 journal and projection rules.

This module owns no persistence or venue transport.  Its immutable values are
shaped for ``append_accounting_journal_event`` from revision 012.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from decimal import (
    MAX_EMAX, MIN_EMIN, ROUND_DOWN, ROUND_HALF_EVEN, Context, Decimal,
    Inexact, InvalidOperation, Overflow, localcontext,
)
from typing import Iterable, Mapping


STRATEGY_QUANTUM = Decimal("0.001")
HOUSE_UNATTRIBUTED = "HOUSE/UNATTRIBUTED"
HOUSE_RESERVE = "HOUSE/RESERVE"
HOUSE_UNALLOCATED_ASSETS = "HOUSE/UNALLOCATED_ASSETS"
HOUSE_ROUNDING = "HOUSE/ROUNDING"
OPENING_ALLOCATION = "OPENING_ALLOCATION"


class IdentityConflict(ValueError):
    """A stable venue/idempotency identity was replayed with different data."""


ECONOMIC_ROOT_METHOD_VERSION = "nt-v4-economic-root-method/v1"
VENUE_IDENTITY_FALLBACK_VERSION = "nt-v4-venue-identity/v1"
_ROOT_SETTLEMENT_STATES = frozenset({"SETTLED", "UNSETTLED", "SUSPENSE"})
_ROOT_ATTRIBUTION_STATES = frozenset({"OWNED", "UNATTRIBUTED", "UNKNOWN"})
_ROOT_METHODS = {
    "FUTURES_REALIZED": "signed_futures_income",
    "FUTURES_FEE": "signed_futures_income",
    "FUTURES_FUNDING": "signed_futures_income",
    "FUTURES_REBATE": "signed_futures_income",
    "SPOT_TRADE": "signed_spot_trade",
    "DEPOSIT": "signed_cash_movement",
    "WITHDRAWAL": "signed_cash_movement",
    "TRANSFER": "paired_transfer",
    "MANUAL_UNMATCHED": "venue_root_suspense",
    "CORRECTION": "append_compensation",
    "RECLASSIFICATION": "append_reclassification",
}
_ROOT_EVENT_TYPES = {
    "FUTURES_REALIZED": frozenset({"TRADE_REALIZED_PNL"}),
    "FUTURES_FEE": frozenset({"COMMISSION"}),
    "FUTURES_FUNDING": frozenset({"FUNDING"}),
    "FUTURES_REBATE": frozenset({"REBATE"}),
    "SPOT_TRADE": frozenset({"SPOT_TRADE"}),
    "DEPOSIT": frozenset({"DEPOSIT"}),
    "WITHDRAWAL": frozenset({"WITHDRAWAL"}),
    "TRANSFER": frozenset({"POOL_TRANSFER"}),
    "MANUAL_UNMATCHED": frozenset({"UNATTRIBUTED"}),
    "CORRECTION": frozenset({"CORRECTION"}),
    "RECLASSIFICATION": frozenset({
        "TRADE_REALIZED_PNL", "COMMISSION", "FUNDING", "REBATE",
        "SPOT_TRADE", "DEPOSIT", "WITHDRAWAL", "POOL_TRANSFER",
    }),
}


@dataclass(frozen=True)
class ExactAmount:
    """A Decimal amount whose known state cannot be confused with zero."""

    value: Decimal | None

    def __post_init__(self) -> None:
        if self.value is not None:
            _decimal_text(self.value)

    @classmethod
    def known(cls, value: Decimal) -> "ExactAmount":
        if not isinstance(value, Decimal):
            raise TypeError("known amounts must be Decimal values")
        return cls(value)

    @classmethod
    def unknown(cls) -> "ExactAmount":
        return cls(None)

    @property
    def is_known(self) -> bool:
        return self.value is not None

    @property
    def state(self) -> str:
        return "known" if self.is_known else "unknown"

    def canonical_value(self) -> str | None:
        return _decimal_text(self.value) if self.value is not None else None


def sum_exact_amounts(amounts: Iterable[ExactAmount]) -> ExactAmount:
    """Sum only complete exact amounts; any unknown keeps the result unknown."""
    materialized = tuple(amounts)
    if any(not isinstance(amount, ExactAmount) for amount in materialized):
        raise TypeError("sum_exact_amounts requires ExactAmount values")
    if not materialized or any(not amount.is_known for amount in materialized):
        return ExactAmount.unknown()
    values = [amount.value for amount in materialized if amount.value]
    if not values:
        return ExactAmount.known(Decimal("0"))
    # Cover the aligned coefficients plus a carry bound for every partial sum.
    # The caller's context must neither round an amount nor absorb our flags.
    high = max(value.adjusted() for value in values)
    low = min(value.as_tuple().exponent for value in values)
    arithmetic = Context(
        prec=high - low + 1 + len(str(len(values))),
        rounding=ROUND_HALF_EVEN, Emin=MIN_EMIN, Emax=MAX_EMAX,
        capitals=1, clamp=0, flags=[], traps=[Inexact, InvalidOperation, Overflow],
    )
    with localcontext(arithmetic):
        return ExactAmount.known(sum(values, Decimal("0")))


def derive_venue_identity(
    event: "JournalEvent",
    *,
    source_endpoint: str,
) -> str:
    """Derive a versioned source identity from immutable journal evidence."""
    source_hash = event.source_payload_hash
    if not isinstance(source_hash, str) or len(source_hash) != 64 or any(
        character not in "0123456789abcdef" for character in source_hash
    ):
        raise ValueError("source_payload_hash is required for identity fallback")
    if not isinstance(source_endpoint, str) or not source_endpoint.strip():
        raise ValueError("source_endpoint is required for identity fallback")
    payload = {
        "version": VENUE_IDENTITY_FALLBACK_VERSION,
        "source_endpoint": source_endpoint,
        "event_type": event.event_type,
        "currency": event.currency,
        "asset": event.asset,
        "amount": _decimal_text(event.amount),
        "event_time_ms": event.event_time_ms,
        "source_payload_hash": source_hash,
        "postings": [
            [
                posting.account_scope,
                posting.account_key,
                posting.component,
                _decimal_text(posting.amount),
                posting.currency,
                posting.asset,
            ]
            for posting in event.postings
        ],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return f"{VENUE_IDENTITY_FALLBACK_VERSION}:{hashlib.sha256(encoded).hexdigest()}"


@dataclass(frozen=True)
class EconomicRoot:
    """Immutable source-backed financial root metadata for PF5.1.

    This is an offline contract value.  It deliberately does not persist or
    dispatch anything; the existing protected repository writer remains the
    only persistence boundary.
    """

    pool_id: str
    epoch_id: str
    source_endpoint: str
    venue_identity: str
    fact_class: str
    event_type: str
    currency: str
    asset: str
    amount: ExactAmount
    effective_time_ms: int
    ingested_at_ms: int
    source_payload_hash: str
    raw_payload_ref: str
    request_id: str
    page_identity: str
    method: str
    method_version: str
    settlement_state: str
    attribution_state: str
    transfer_group_id: str | None = None
    compensates_root: str | None = None
    reclassifies_root: str | None = None
    venue_identity_method: str = "venue_identity:source"

    def __post_init__(self) -> None:
        required_text = (
            "pool_id",
            "epoch_id",
            "source_endpoint",
            "venue_identity",
            "fact_class",
            "event_type",
            "currency",
            "asset",
            "source_payload_hash",
            "raw_payload_ref",
            "request_id",
            "page_identity",
            "method",
            "method_version",
        )
        for name in required_text:
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if (
            len(self.source_payload_hash) != 64
            or any(
                character not in "0123456789abcdef"
                for character in self.source_payload_hash
            )
        ):
            raise ValueError(
                "source_payload_hash must be a lowercase SHA-256 hex digest"
            )
        if self.venue_identity_method not in {
            "venue_identity:source",
            VENUE_IDENTITY_FALLBACK_VERSION,
        }:
            raise ValueError("unsupported venue identity method")
        if self.venue_identity_method == VENUE_IDENTITY_FALLBACK_VERSION and not (
            self.venue_identity.startswith(f"{VENUE_IDENTITY_FALLBACK_VERSION}:")
        ):
            raise ValueError("fallback venue identity has an invalid prefix")
        if not isinstance(self.amount, ExactAmount):
            raise TypeError("amount must be an ExactAmount")
        for name in ("effective_time_ms", "ingested_at_ms"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.method_version != ECONOMIC_ROOT_METHOD_VERSION:
            raise ValueError("unsupported economic-root method_version")
        expected_method = _ROOT_METHODS.get(self.fact_class)
        if expected_method is None:
            raise ValueError(f"unsupported economic fact class: {self.fact_class}")
        if self.event_type not in _ROOT_EVENT_TYPES[self.fact_class]:
            raise ValueError(
                f"event_type does not match fact class {self.fact_class}"
            )
        if self.method != expected_method:
            raise ValueError(f"method does not match fact class {self.fact_class}")
        if self.settlement_state not in _ROOT_SETTLEMENT_STATES:
            raise ValueError("invalid settlement state")
        if self.attribution_state not in _ROOT_ATTRIBUTION_STATES:
            raise ValueError("invalid attribution state")
        if not self.amount.is_known and self.settlement_state == "SETTLED":
            raise ValueError("unknown amount cannot be settled")
        if self.fact_class == "MANUAL_UNMATCHED" and (
            self.settlement_state not in {"UNSETTLED", "SUSPENSE"}
            or self.attribution_state not in {"UNATTRIBUTED", "UNKNOWN"}
        ):
            raise ValueError(
                "manual/unmatched root must remain suspense and unattributed"
            )
        if self.fact_class == "TRANSFER":
            if (
                not isinstance(self.transfer_group_id, str)
                or not self.transfer_group_id.strip()
            ):
                raise ValueError("transfer requires a transfer_group_id")
        if self.fact_class == "CORRECTION" and not self.compensates_root:
            raise ValueError("correction requires lineage")
        if self.fact_class == "RECLASSIFICATION":
            if not self.reclassifies_root:
                raise ValueError("reclassification requires lineage")
            if not self.amount.is_known or self.amount.value != Decimal("0"):
                raise ValueError("reclassification must be known zero-net")
        if self.compensates_root is not None and self.reclassifies_root is not None:
            raise ValueError("root cannot compensate and reclassify together")

    @property
    def identity(self) -> tuple[str, str, str, str]:
        """The canonical `(pool, epoch, endpoint, venue)` source identity."""
        return (self.pool_id, self.epoch_id, self.source_endpoint, self.venue_identity)

    @property
    def root_id(self) -> str:
        return json.dumps(self.identity, separators=(",", ":"))

    def canonical_payload(self) -> dict[str, object]:
        """Return economic identity/content, excluding fetch-context metadata."""
        return {
            "identity": list(self.identity),
            "fact_class": self.fact_class,
            "event_type": self.event_type,
            "currency": self.currency,
            "asset": self.asset,
            "amount": {
                "state": self.amount.state,
                "value": self.amount.canonical_value(),
            },
            "effective_time_ms": self.effective_time_ms,
            "source_payload_hash": self.source_payload_hash,
            "method": self.method,
            "method_version": self.method_version,
            "settlement_state": self.settlement_state,
            "attribution_state": self.attribution_state,
            "transfer_group_id": self.transfer_group_id,
            "compensates_root": self.compensates_root,
            "reclassifies_root": self.reclassifies_root,
        }

    @property
    def content_hash(self) -> str:
        payload = json.dumps(
            self.canonical_payload(), sort_keys=True, separators=(",", ":")
        ).encode()
        return hashlib.sha256(payload).hexdigest()

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> "EconomicRoot":
        allowed = {
            "pool_id",
            "epoch_id",
            "source_endpoint",
            "venue_identity",
            "fact_class",
            "event_type",
            "currency",
            "asset",
            "amount",
            "effective_time_ms",
            "ingested_at_ms",
            "source_payload_hash",
            "raw_payload_ref",
            "request_id",
            "page_identity",
            "method",
            "method_version",
            "settlement_state",
            "attribution_state",
            "transfer_group_id",
            "compensates_root",
            "reclassifies_root",
            "venue_identity_method",
        }
        if not isinstance(value, Mapping):
            raise TypeError("economic root must be a mapping")
        unexpected = set(value) - allowed
        if unexpected:
            raise ValueError(f"unknown economic-root fields: {sorted(unexpected)}")
        amount = value.get("amount")
        if not isinstance(amount, Mapping):
            raise TypeError("amount must be a mapping")
        if set(amount) - {"state", "value"}:
            raise ValueError("unknown amount fields")
        state = amount.get("state")
        if state == "known":
            raw_value = amount.get("value")
            if not isinstance(raw_value, str):
                raise TypeError("known amount must use a Decimal string")
            parsed_amount = ExactAmount.known(Decimal(raw_value))
        elif state == "unknown":
            if "value" in amount and amount.get("value") is not None:
                raise ValueError("unknown amount cannot carry a value")
            parsed_amount = ExactAmount.unknown()
        else:
            raise ValueError("amount state must be known or unknown")
        fields = dict(value)
        fields["amount"] = parsed_amount
        return cls(**fields)

    @classmethod
    def from_journal_event(
        cls,
        event: "JournalEvent",
        *,
        pool_id: str,
        epoch_id: str,
        source_endpoint: str,
        fact_class: str,
        method: str,
        method_version: str,
        ingested_at_ms: int,
        raw_payload_ref: str,
        request_id: str,
        page_identity: str,
        settlement_state: str = "SETTLED",
        attribution_state: str = "UNATTRIBUTED",
        transfer_group_id: str | None = None,
        compensates_root: str | None = None,
        reclassifies_root: str | None = None,
    ) -> "EconomicRoot":
        if event.source_payload_hash is None:
            raise ValueError("journal event lacks immutable source evidence")
        if event.source_identity:
            venue_identity = event.source_identity
            venue_identity_method = "venue_identity:source"
        else:
            venue_identity = derive_venue_identity(
                event, source_endpoint=source_endpoint,
            )
            venue_identity_method = VENUE_IDENTITY_FALLBACK_VERSION
        return cls(
            pool_id=pool_id,
            epoch_id=epoch_id,
            source_endpoint=source_endpoint,
            venue_identity=venue_identity,
            fact_class=fact_class,
            event_type=event.event_type,
            currency=event.currency,
            asset=event.asset,
            amount=ExactAmount.known(event.amount),
            effective_time_ms=event.event_time_ms,
            ingested_at_ms=ingested_at_ms,
            source_payload_hash=event.source_payload_hash,
            raw_payload_ref=raw_payload_ref,
            request_id=request_id,
            page_identity=page_identity,
            method=method,
            method_version=method_version,
            settlement_state=settlement_state,
            attribution_state=attribution_state,
            transfer_group_id=transfer_group_id,
            compensates_root=compensates_root,
            reclassifies_root=reclassifies_root,
            venue_identity_method=venue_identity_method,
        )


def dedupe_economic_roots(
    roots: Iterable[EconomicRoot],
) -> tuple[EconomicRoot, ...]:
    """Treat exact overlap replay as a no-op and changed content as a conflict."""
    by_identity: dict[tuple[str, str, str, str], EconomicRoot] = {}
    for root in roots:
        if not isinstance(root, EconomicRoot):
            raise TypeError("dedupe_economic_roots requires EconomicRoot values")
        prior = by_identity.get(root.identity)
        if prior is not None and prior.content_hash != root.content_hash:
            raise IdentityConflict(f"conflicting economic root for {root.root_id}")
        if prior is None:
            by_identity[root.identity] = root
    return tuple(
        sorted(
            by_identity.values(),
            key=lambda root: (root.effective_time_ms, root.root_id),
        )
    )


def validate_economic_root_lineage(
    roots: Iterable[EconomicRoot],
) -> tuple[str, ...]:
    """Validate append-only lineage and balanced internal transfer groups."""
    materialized = tuple(roots)
    canonical = dedupe_economic_roots(materialized)
    by_id = {root.root_id: root for root in canonical}
    for root in canonical:
        parent_id = root.compensates_root or root.reclassifies_root
        if parent_id is None:
            continue
        parent = by_id.get(parent_id)
        if parent is None:
            raise ValueError("lineage target is missing")
        if parent.root_id == root.root_id:
            raise ValueError("lineage cannot reference itself")
        if root.currency != parent.currency or root.asset != parent.asset:
            raise ValueError("lineage currency or asset differs")
        if root.compensates_root is not None:
            if root.fact_class != "CORRECTION":
                raise ValueError("correction lineage is invalid")
            if (
                not root.amount.is_known
                or not parent.amount.is_known
                or root.amount.value != parent.amount.value.copy_negate()
            ):
                raise ValueError("correction lineage is not an exact inverse")
        if root.reclassifies_root is not None:
            if (
                root.fact_class != "RECLASSIFICATION"
                or not root.amount.is_known
                or root.amount.value != Decimal("0")
            ):
                raise ValueError("reclassification lineage is invalid")
    transfer_groups: dict[str, list[EconomicRoot]] = {}
    for root in canonical:
        if root.fact_class == "TRANSFER":
            if root.transfer_group_id is None:
                raise ValueError("transfer root lacks a transfer group")
            transfer_groups.setdefault(root.transfer_group_id, []).append(root)
    for group_id, legs in transfer_groups.items():
        if len(legs) != 2:
            raise ValueError(
                f"transfer group {group_id} must contain exactly two balanced legs"
            )
        if any(not leg.amount.is_known for leg in legs):
            raise ValueError(f"transfer group {group_id} has unknown amount")
        if len({(leg.currency, leg.asset) for leg in legs}) != 1:
            raise ValueError(f"transfer group {group_id} currency or asset differs")
        if legs[0].amount.value != legs[1].amount.value.copy_negate():
            raise ValueError(f"transfer group {group_id} is not balanced")
        if not any(leg.amount.value > 0 for leg in legs) or not any(
            leg.amount.value < 0 for leg in legs
        ):
            raise ValueError(f"transfer group {group_id} lacks debit and credit legs")
    parent_by_id = {
        root.root_id: root.compensates_root or root.reclassifies_root
        for root in canonical
        if root.compensates_root is not None or root.reclassifies_root is not None
    }
    for start_id in parent_by_id:
        seen: set[str] = set()
        current_id: str | None = start_id
        while current_id in parent_by_id:
            if current_id in seen:
                raise ValueError("lineage cycle detected")
            seen.add(current_id)
            current_id = parent_by_id[current_id]
    return tuple(root.root_id for root in materialized)


@dataclass(frozen=True)
class OpeningStrategyAllocation:
    strategy_id: str
    allocation_pct: Decimal
    unrounded_amount: Decimal
    opening_amount: Decimal
    rounding_residual: Decimal


@dataclass(frozen=True)
class OpeningAllocationPlan:
    baseline: Decimal
    allocation_total_pct: Decimal
    allocations: tuple[OpeningStrategyAllocation, ...]
    house_reserve: Decimal


def opening_allocation_plan(
    baseline: Decimal,
    allocations: Iterable[tuple[str, Decimal]],
) -> OpeningAllocationPlan:
    """Build the exact clean-reset opening split without losing precision."""
    _decimal_text(baseline)
    if baseline < 0:
        raise ValueError("opening baseline cannot be negative")
    materialized = tuple(allocations)
    if not materialized:
        raise ValueError("at least one strategy allocation is required")
    seen: set[str] = set()
    total_pct = Decimal("0")
    planned: list[OpeningStrategyAllocation] = []
    for strategy_id, allocation_pct in sorted(materialized, key=lambda item: item[0]):
        if (
            type(strategy_id) is not str
            or not strategy_id.strip()
            or strategy_id != strategy_id.strip()
        ):
            raise ValueError("strategy_id must be a non-empty trimmed string")
        if strategy_id in seen:
            raise ValueError("duplicate strategy allocation")
        seen.add(strategy_id)
        _decimal_text(allocation_pct)
        if allocation_pct < 0:
            raise ValueError("allocation percentage cannot be negative")
        total_pct += allocation_pct
        if total_pct > 100:
            raise ValueError("allocation total cannot exceed 100 percent")
        unrounded = baseline * allocation_pct / Decimal("100")
        opening = unrounded.quantize(STRATEGY_QUANTUM, rounding=ROUND_DOWN)
        planned.append(OpeningStrategyAllocation(
            strategy_id=strategy_id,
            allocation_pct=allocation_pct,
            unrounded_amount=unrounded,
            opening_amount=opening,
            rounding_residual=unrounded - opening,
        ))
    allocated_exact = sum(
        (item.unrounded_amount for item in planned), Decimal("0")
    )
    return OpeningAllocationPlan(
        baseline=baseline,
        allocation_total_pct=total_pct,
        allocations=tuple(planned),
        house_reserve=baseline - allocated_exact,
    )


def _decimal_text(value: Decimal) -> str:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError("authoritative amounts must be finite Decimal values")
    if value.is_zero():
        return "0"
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


@dataclass(frozen=True)
class Posting:
    account_scope: str
    account_key: str
    component: str
    amount: Decimal
    currency: str
    asset: str

    def __post_init__(self) -> None:
        _decimal_text(self.amount)
        if self.account_scope not in {"POOL", "HOUSE", "STRATEGY"}:
            raise ValueError("invalid posting account scope")

    def payload(self) -> dict[str, str]:
        return {
            "account_scope": self.account_scope,
            "account_key": self.account_key,
            "component": self.component,
            "amount": _decimal_text(self.amount),
            "currency": self.currency,
            "asset": self.asset,
        }


@dataclass(frozen=True)
class JournalEvent:
    idempotency_key: str
    event_type: str
    currency: str
    asset: str
    amount: Decimal
    event_time_ms: int
    postings: tuple[Posting, ...]
    source_identity: str | None = None
    source_payload_hash: str | None = None
    compensates_identity: str | None = None
    reclassifies_identity: str | None = None

    def __post_init__(self) -> None:
        _decimal_text(self.amount)
        if not self.idempotency_key or not self.postings:
            raise ValueError("journal identity and postings are required")
        if sum((posting.amount for posting in self.postings), Decimal("0")) != self.amount:
            raise ValueError("postings do not conserve the exact event amount")
        if any(
            posting.currency != self.currency or posting.asset != self.asset
            for posting in self.postings
        ):
            raise ValueError("posting domain differs from journal event domain")
        if self.reclassifies_identity is not None:
            if self.amount != 0:
                raise ValueError("strategy reclassification must be zero-net")
            if self.source_identity is not None or self.compensates_identity is not None:
                raise ValueError(
                    "strategy reclassification cannot be a source event or compensation"
                )

    def canonical_bytes(self) -> bytes:
        value = {
            "idempotency_key": self.idempotency_key,
            "event_type": self.event_type,
            "currency": self.currency,
            "asset": self.asset,
            "amount": _decimal_text(self.amount),
            "event_time_ms": self.event_time_ms,
            "source_identity": self.source_identity,
            "source_payload_hash": self.source_payload_hash,
            "compensates_identity": self.compensates_identity,
            "reclassifies_identity": self.reclassifies_identity,
            "postings": [posting.payload() for posting in self.postings],
        }
        return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.canonical_bytes()).hexdigest()


_FUTURES_COMPONENTS = {
    "REALIZED_PNL": "TRADE_REALIZED_PNL",
    "COMMISSION": "COMMISSION",
    "FUNDING_FEE": "FUNDING",
    "TRANSFER": "POOL_TRANSFER",
}


def futures_income_journal_event(source) -> JournalEvent:
    component = _FUTURES_COMPONENTS.get(source.income_type, "UNATTRIBUTED")
    amount = source.amount
    account_key = HOUSE_RESERVE if component == "POOL_TRANSFER" else HOUSE_UNATTRIBUTED
    return JournalEvent(
        idempotency_key=f"venue:{source.venue_identity}",
        event_type=component,
        currency="USDT",
        asset=source.asset,
        amount=amount,
        event_time_ms=source.event_time_ms,
        source_identity=source.venue_identity,
        source_payload_hash=source.raw_payload_hash,
        postings=(
            Posting("HOUSE", account_key, component, amount, "USDT", source.asset),
        ),
    )


def futures_realized_total(events: Iterable[JournalEvent]) -> Decimal:
    approved = {"TRADE_REALIZED_PNL", "COMMISSION", "FUNDING"}
    return sum(
        (
            event.amount for event in economically_effective_events(events)
            if event.event_type in approved
            and event.currency == "USDT" and event.asset == "USDT"
        ),
        Decimal("0"),
    )


def economically_effective_events(
    events: Iterable[JournalEvent],
) -> tuple[JournalEvent, ...]:
    """Return original economics after arbitrary exact inverse chains.

    Revision 012 stores every correction as another immutable posting.  A
    correction of a correction therefore restores the parent economics.  We
    collapse each acyclic correction graph to its non-correction root and
    require its immutable sum to be either exactly zero or exactly the root.
    """
    materialized = tuple(events)
    effective_keys = validate_attribution_correction_topology(materialized)
    return tuple(
        event for event in materialized
        if event.event_type != "CORRECTION"
        and event.idempotency_key in effective_keys
    )


def post_baseline_economic_events(
    events: Iterable[JournalEvent],
) -> tuple[JournalEvent, ...]:
    """Return effective movement after the epoch opening balance."""
    return tuple(
        event for event in economically_effective_events(events)
        if event.event_type != OPENING_ALLOCATION
    )


def _posting_totals(event_values: Iterable[JournalEvent]) -> dict[tuple, Decimal]:
    totals: dict[tuple, Decimal] = {}
    for event in event_values:
        for posting in event.postings:
            key = (
                posting.account_scope, posting.account_key, posting.component,
                posting.currency, posting.asset,
            )
            totals[key] = totals.get(key, Decimal("0")) + posting.amount
    return {key: amount for key, amount in totals.items() if amount != 0}


def effective_original_event_keys(
    events: Iterable[JournalEvent],
) -> frozenset[str]:
    """Validate correction topology and return roots with live economics."""
    materialized = tuple(events)
    by_key: dict[str, JournalEvent] = {}
    for event in materialized:
        prior = by_key.get(event.idempotency_key)
        if prior is not None and prior.content_hash != event.content_hash:
            raise IdentityConflict(
                f"conflicting event for {event.idempotency_key}"
            )
        by_key[event.idempotency_key] = event

    state: dict[str, int] = {}
    roots: dict[str, str] = {}

    def root_for(key: str) -> str:
        visit_state = state.get(key, 0)
        if visit_state == 1:
            raise ValueError("journal correction graph contains a cycle")
        if visit_state == 2:
            return roots[key]
        state[key] = 1
        event = by_key[key]
        if event.event_type == "CORRECTION":
            target_key = event.compensates_identity
            if not target_key or target_key not in by_key:
                raise ValueError("journal correction target is missing")
            target = by_key[target_key]
            if target.event_type == OPENING_ALLOCATION:
                raise ValueError("opening allocation cannot be compensated")
            if (
                event.amount != -target.amount
                or _posting_totals((event, target))
            ):
                raise ValueError("journal correction is not an exact inverse")
            root = root_for(target_key)
        else:
            if event.compensates_identity is not None:
                raise ValueError("non-correction event has a correction target")
            root = key
        state[key] = 2
        roots[key] = root
        return root

    grouped: dict[str, list[JournalEvent]] = {}
    for key, event in by_key.items():
        grouped.setdefault(root_for(key), []).append(event)

    effective = set()
    for root_key, members in grouped.items():
        root = by_key[root_key]
        total_amount = sum((event.amount for event in members), Decimal("0"))
        postings = _posting_totals(members)
        root_postings = _posting_totals((root,))
        if total_amount == 0 and not postings:
            continue
        if total_amount != root.amount or postings != root_postings:
            raise ValueError("journal correction graph has partial economics")
        effective.add(root_key)
    return frozenset(effective)


def validate_attribution_correction_topology(
    events: Iterable[JournalEvent],
) -> frozenset[str]:
    """Require reclassification and source root to share effective state."""
    materialized = tuple(events)
    effective = effective_original_event_keys(materialized)
    by_key = {event.idempotency_key: event for event in materialized}
    for event in materialized:
        root_key = event.reclassifies_identity
        if root_key is None:
            continue
        if root_key not in by_key:
            raise ValueError("strategy reclassification root is missing")
        if ((event.idempotency_key in effective)
                != (root_key in effective)):
            raise ValueError(
                "strategy reclassification and source root have unequal effective state"
            )
    return effective


def cash_movement_journal_event(
    *, identity: str, event_type: str, asset: str, amount: Decimal,
    event_time_ms: int, currency: str = "USDT", payload_hash: str | None = None,
    account_key: str = HOUSE_RESERVE,
) -> JournalEvent:
    if event_type not in {"DEPOSIT", "WITHDRAWAL", "POOL_TRANSFER"}:
        raise ValueError("cash movement requires an explicit capital-movement type")
    return JournalEvent(
        idempotency_key=f"venue:{identity}", event_type=event_type,
        currency=currency, asset=asset, amount=amount,
        event_time_ms=event_time_ms, source_identity=identity,
        source_payload_hash=payload_hash,
        postings=(Posting("HOUSE", account_key, event_type, amount, currency, asset),),
    )


def cashflow_journal_event(
    source, *, currency: str = "USDT", pool_kind: str | None = None,
) -> JournalEvent:
    if getattr(source, "is_settled", True) is not True:
        raise ValueError("cash movement must be settled before journal posting")
    amount = source.amount
    transfer_type = getattr(source, "transfer_type", None)
    if source.event_type == "POOL_TRANSFER" and transfer_type:
        if pool_kind not in {"FUTURES", "SPOT"}:
            raise ValueError("internal transfers require an explicit target pool")
        futures_directions = {
            "MAIN_UMFUTURE": Decimal("1"),
            "UMFUTURE_MAIN": Decimal("-1"),
        }
        if transfer_type not in futures_directions:
            raise ValueError(f"unsupported transfer type for USDT pools: {transfer_type}")
        direction = futures_directions[transfer_type]
        if pool_kind == "SPOT":
            direction = -direction
        amount = abs(amount) * direction
    return cash_movement_journal_event(
        identity=source.venue_identity, event_type=source.event_type,
        asset=source.asset, amount=amount, event_time_ms=source.event_time_ms,
        currency=currency, payload_hash=source.raw_payload_hash,
        account_key=(
            HOUSE_UNALLOCATED_ASSETS
            if source.asset != "USDT" and amount > 0
            else HOUSE_RESERVE
        ),
    )


def allocate_strategy_amount(
    *, amount: Decimal, strategy_key: str, component: str,
    currency: str, asset: str,
) -> tuple[Posting, Posting]:
    _decimal_text(amount)
    strategy_amount = amount.quantize(STRATEGY_QUANTUM, rounding=ROUND_DOWN)
    residual = amount - strategy_amount
    return (
        Posting("STRATEGY", strategy_key, component, strategy_amount, currency, asset),
        Posting("HOUSE", HOUSE_ROUNDING, "ROUNDING", residual, currency, asset),
    )


def compensate_event(
    original: JournalEvent, *, identity: str, event_time_ms: int,
) -> JournalEvent:
    if original.event_type == OPENING_ALLOCATION:
        raise ValueError("opening allocation cannot be compensated")
    return JournalEvent(
        idempotency_key=f"correction:{identity}", event_type="CORRECTION",
        currency=original.currency, asset=original.asset, amount=-original.amount,
        event_time_ms=event_time_ms, compensates_identity=original.idempotency_key,
        postings=tuple(
            Posting(
                posting.account_scope,
                posting.account_key,
                posting.component,
                -posting.amount, posting.currency, posting.asset,
            )
            for posting in original.postings
        ),
    )


def compensate_attributed_event(
    original: JournalEvent,
    reclassification: JournalEvent,
    *,
    identity: str,
    event_time_ms: int,
) -> tuple[JournalEvent, JournalEvent]:
    """Build the only safe correction order for an attributed economic root."""
    if (
        reclassification.reclassifies_identity != original.idempotency_key
        or reclassification.event_type != original.event_type
        or reclassification.amount != 0
    ):
        raise ValueError("attribution does not belong to the economic root")
    return (
        compensate_event(
            reclassification,
            identity=f"{identity}:attribution",
            event_time_ms=event_time_ms,
        ),
        compensate_event(
            original,
            identity=f"{identity}:root",
            event_time_ms=event_time_ms,
        ),
    )


BalanceKey = tuple[str, str, str, str, str]


@dataclass
class LedgerProjection:
    balances: dict[BalanceKey, Decimal] = field(default_factory=dict)
    _event_hashes: dict[str, str] = field(default_factory=dict)

    def apply(self, event: JournalEvent) -> bool:
        prior = self._event_hashes.get(event.idempotency_key)
        if prior is not None:
            if prior != event.content_hash:
                raise IdentityConflict(
                    f"conflicting event for {event.idempotency_key}"
                )
            return False
        for posting in event.postings:
            key = (
                posting.account_scope, posting.account_key, posting.component,
                posting.currency, posting.asset,
            )
            self.balances[key] = self.balances.get(key, Decimal("0")) + posting.amount
        self._event_hashes[event.idempotency_key] = event.content_hash
        return True

    def balance(
        self, account_scope: str, account_key: str, component: str,
        currency: str, asset: str,
    ) -> Decimal:
        return self.balances.get(
            (account_scope, account_key, component, currency, asset), Decimal("0")
        )

    def canonical_bytes(self) -> bytes:
        rows = [
            [*key, _decimal_text(value)]
            for key, value in sorted(self.balances.items())
        ]
        return json.dumps(rows, separators=(",", ":")).encode()

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.canonical_bytes()).hexdigest()


def rebuild_projection(events: Iterable[JournalEvent]) -> LedgerProjection:
    materialized = tuple(events)
    validate_attribution_correction_topology(materialized)
    projection = LedgerProjection()
    for event in sorted(
        materialized, key=lambda item: (item.event_time_ms, item.idempotency_key)
    ):
        projection.apply(event)
    return projection


@dataclass
class _Inventory:
    quantity: Decimal = Decimal("0")
    cost: Decimal = Decimal("0")
    basis_known: bool = True


class SpotProjection:
    """Weighted-average Spot basis and native-asset conservation projection."""

    def __init__(
        self, *, opening_assets: Mapping[str, Decimal] | None = None,
        opening_costs: Mapping[str, Decimal] | None = None,
        unknown_basis_assets: Iterable[str] = (),
    ):
        opening_assets = opening_assets or {}
        opening_costs = opening_costs or {}
        self._inventory = {
            asset: _Inventory(quantity, opening_costs.get(asset, Decimal("0")))
            for asset, quantity in opening_assets.items()
        }
        for asset in unknown_basis_assets:
            if asset not in self._inventory:
                raise ValueError("unknown-basis asset lacks opening quantity")
            self._inventory[asset].basis_known = False
        self._opening_assets = dict(opening_assets)
        self.usdt_cash_change = Decimal("0")
        self.realized_pnl = Decimal("0")
        self.native_fee_cost_basis: dict[str, Decimal] = {}
        self.native_fee_quote_value: dict[str, Decimal] = {}
        self.native_fee_disposal_pnl = Decimal("0")
        self.native_fee_disposal_by_identity: dict[str, Decimal] = {}
        self.quote_disposal_by_identity: dict[str, Decimal] = {}
        self._unresolved: dict[str, str] = {}
        self._hashes: dict[str, str] = {}

    @property
    def applied_identities(self) -> tuple[str, ...]:
        return tuple(self._hashes)

    @property
    def unresolved_identities(self) -> tuple[str, ...]:
        return tuple(self._unresolved)

    def asset_quantity(self, asset: str) -> Decimal:
        return self._inventory.get(asset, _Inventory()).quantity

    def cost_quantity(self, asset: str) -> Decimal:
        return self.asset_quantity(asset)

    def cost_basis(self, asset: str) -> Decimal:
        return self._inventory.get(asset, _Inventory()).cost

    def asset_change(self, asset: str) -> Decimal:
        return self.asset_quantity(asset) - self._opening_assets.get(
            asset, Decimal("0")
        )

    def _inventory_for(self, asset: str) -> _Inventory:
        return self._inventory.setdefault(asset, _Inventory())

    def apply_cashflow(self, source, *, pool_kind: str = "SPOT") -> bool:
        identity = source.venue_identity
        content_hash = source.raw_payload_hash
        previous = self._hashes.get(identity)
        if previous is not None:
            if previous != content_hash:
                raise IdentityConflict(f"conflicting cash movement for {identity}")
            return False
        event = cashflow_journal_event(source, pool_kind=pool_kind)
        if event.asset == "USDT":
            self.usdt_cash_change += event.amount
        else:
            inventory = self._inventory_for(event.asset)
            if event.amount < 0 and inventory.quantity > 0 and inventory.cost:
                explained_removal = min(-event.amount, inventory.quantity)
                inventory.cost -= (
                    inventory.cost / inventory.quantity * explained_removal
                )
            inventory.quantity += event.amount
            if event.amount > 0:
                inventory.basis_known = False
        self._hashes[identity] = content_hash
        return True

    def canonical_bytes(self) -> bytes:
        value = {
            "usdt_cash_change": _decimal_text(self.usdt_cash_change),
            "realized_pnl": _decimal_text(self.realized_pnl),
            "inventory": [
                [
                    asset, _decimal_text(item.quantity), _decimal_text(item.cost),
                    item.basis_known,
                ]
                for asset, item in sorted(self._inventory.items())
            ],
            "events": sorted(self._hashes.items()),
            "native_fee_cost_basis": [
                [asset, _decimal_text(cost)]
                for asset, cost in sorted(self.native_fee_cost_basis.items())
            ],
            "native_fee_quote_value": [
                [asset, _decimal_text(value)]
                for asset, value in sorted(self.native_fee_quote_value.items())
            ],
            "native_fee_disposal_pnl": _decimal_text(
                self.native_fee_disposal_pnl
            ),
            "native_fee_disposal_by_identity": [
                [identity, _decimal_text(value)]
                for identity, value in sorted(
                    self.native_fee_disposal_by_identity.items()
                )
            ],
            "quote_disposal_by_identity": [
                [identity, _decimal_text(value)]
                for identity, value in sorted(
                    self.quote_disposal_by_identity.items()
                )
            ],
            "unresolved": sorted(self._unresolved.items()),
        }
        return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()

    def _validate_third_asset_fee(self, trade) -> Decimal:
        quote_value = getattr(trade, "commission_quote_value", None)
        valuation_time = getattr(trade, "commission_valuation_time_ms", None)
        valuation_hash = getattr(trade, "commission_valuation_hash", None)
        if (
            quote_value is None
            or valuation_time != trade.event_time_ms
            or not isinstance(valuation_hash, str)
            or not valuation_hash
        ):
            raise ValueError(
                "third-asset fee requires exact timestamped valuation evidence"
            )
        _decimal_text(quote_value)
        if quote_value < 0:
            raise ValueError("third-asset fee valuation cannot be negative")
        fee_inventory = self._inventory_for(trade.commission_asset)
        if trade.commission > fee_inventory.quantity:
            raise ValueError("third-asset fee exceeds explained inventory")
        if not fee_inventory.basis_known:
            raise ValueError("third-asset fee requires exact basis evidence")
        return quote_value

    def _quote_usdt_value(self, trade) -> Decimal | None:
        if trade.quote_asset == "USDT":
            return trade.quote_quantity
        value = getattr(trade, "quote_usdt_value", None)
        valuation_time = getattr(trade, "quote_valuation_time_ms", None)
        valuation_hash = getattr(trade, "quote_valuation_hash", None)
        if (
            value is None
            or valuation_time != trade.event_time_ms
            or not isinstance(valuation_hash, str)
            or not valuation_hash
        ):
            return None
        _decimal_text(value)
        if value < 0:
            return None
        return value

    def _remove_inventory(self, asset: str, quantity: Decimal) -> Decimal:
        inventory = self._inventory_for(asset)
        if quantity > inventory.quantity:
            raise ValueError(f"{asset} disposal exceeds explained inventory")
        if not inventory.basis_known:
            raise ValueError(f"{asset} disposal requires exact basis evidence")
        average = inventory.cost / inventory.quantity if inventory.quantity else Decimal("0")
        consumed = average * quantity
        inventory.quantity -= quantity
        inventory.cost -= consumed
        return consumed

    def _consume_third_asset_fee(
        self, trade, *, quote_value: Decimal | None = None,
    ) -> Decimal:
        if quote_value is None:
            quote_value = self._validate_third_asset_fee(trade)
        fee_inventory = self._inventory_for(trade.commission_asset)
        average_fee_basis = (
            fee_inventory.cost / fee_inventory.quantity
            if fee_inventory.quantity else Decimal("0")
        )
        consumed_basis = average_fee_basis * trade.commission
        fee_inventory.quantity -= trade.commission
        fee_inventory.cost -= consumed_basis
        self.native_fee_cost_basis[trade.commission_asset] = (
            self.native_fee_cost_basis.get(trade.commission_asset, Decimal("0"))
            + consumed_basis
        )
        self.native_fee_quote_value[trade.commission_asset] = (
            self.native_fee_quote_value.get(trade.commission_asset, Decimal("0"))
            + quote_value
        )
        disposal_pnl = quote_value - consumed_basis
        self.native_fee_disposal_pnl += disposal_pnl
        self.native_fee_disposal_by_identity[trade.venue_identity] = disposal_pnl
        self.realized_pnl += disposal_pnl
        return quote_value

    def apply_trade(self, trade) -> bool:
        identity = trade.venue_identity
        content_hash = trade.raw_payload_hash
        previous = self._hashes.get(identity)
        if previous is not None:
            if previous != content_hash:
                raise IdentityConflict(f"conflicting spot trade for {identity}")
            return False
        quote_usdt_value = self._quote_usdt_value(trade)
        if quote_usdt_value is None:
            self._unresolved[identity] = "missing exact quote-to-USDT valuation"
            self._hashes[identity] = content_hash
            return True
        third_fee_quote_value = None
        if (
            trade.commission
            and trade.commission_asset not in {trade.base_asset, trade.quote_asset}
        ):
            third_fee_quote_value = self._validate_third_asset_fee(trade)
        base = self._inventory_for(trade.base_asset)
        if trade.is_buyer:
            received = trade.quantity
            acquired_cost = quote_usdt_value
            quote_fee_value = Decimal("0")
            if trade.commission_asset == trade.quote_asset:
                if trade.quote_asset == "USDT":
                    quote_fee_value = trade.commission
                elif trade.quote_quantity:
                    quote_fee_value = (
                        quote_usdt_value / trade.quote_quantity * trade.commission
                    )
                else:
                    raise ValueError("quote fee lacks exact USDT conversion")
                acquired_cost += quote_fee_value
            if trade.quote_asset == "USDT":
                self.usdt_cash_change -= trade.quote_quantity
                if trade.commission_asset == trade.quote_asset:
                    self.usdt_cash_change -= trade.commission
            else:
                quote_removal = trade.quote_quantity
                if trade.commission_asset == trade.quote_asset:
                    quote_removal += trade.commission
                quote_basis = self._remove_inventory(
                    trade.quote_asset, quote_removal
                )
                quote_disposal_pnl = (
                    quote_usdt_value + quote_fee_value - quote_basis
                )
                self.quote_disposal_by_identity[identity] = quote_disposal_pnl
                self.realized_pnl += quote_disposal_pnl
            if trade.commission_asset == trade.base_asset:
                received -= trade.commission
            elif (
                trade.commission
                and trade.commission_asset != trade.quote_asset
            ):
                self._consume_third_asset_fee(
                    trade, quote_value=third_fee_quote_value,
                )
                self.realized_pnl -= third_fee_quote_value
            if received < 0:
                raise ValueError("spot buy fee exceeds received inventory")
            base.quantity += received
            base.cost += acquired_cost
        else:
            removed = trade.quantity
            fee_removed = trade.commission if trade.commission_asset == trade.base_asset else Decimal("0")
            total_removed = removed + fee_removed
            if total_removed > base.quantity:
                raise ValueError("spot sale exceeds explained inventory")
            if not base.basis_known:
                raise ValueError("spot sale requires exact basis evidence")
            sold_cost = self._remove_inventory(trade.base_asset, total_removed)
            net_proceeds = quote_usdt_value
            if trade.quote_asset == "USDT":
                self.usdt_cash_change += trade.quote_quantity
            if trade.commission_asset == trade.quote_asset:
                if trade.quote_asset == "USDT":
                    fee_value = trade.commission
                    self.usdt_cash_change -= trade.commission
                elif trade.quote_quantity:
                    fee_value = (
                        quote_usdt_value / trade.quote_quantity * trade.commission
                    )
                else:
                    raise ValueError("quote fee lacks exact USDT conversion")
                net_proceeds -= fee_value
            elif trade.commission_asset not in {trade.base_asset, trade.quote_asset} and trade.commission:
                net_proceeds -= self._consume_third_asset_fee(
                    trade, quote_value=third_fee_quote_value,
                )
            if trade.quote_asset != "USDT":
                received_quote = trade.quote_quantity
                if trade.commission_asset == trade.quote_asset:
                    received_quote -= trade.commission
                quote_inventory = self._inventory_for(trade.quote_asset)
                quote_inventory.quantity += received_quote
                quote_inventory.cost += net_proceeds
            self.realized_pnl += net_proceeds - sold_cost
        self._hashes[identity] = content_hash
        return True


def rebuild_spot_projection(
    trades: Iterable, *, opening_assets: Mapping[str, Decimal] | None = None,
    opening_costs: Mapping[str, Decimal] | None = None,
) -> SpotProjection:
    projection = SpotProjection(opening_assets=opening_assets, opening_costs=opening_costs)
    for trade in sorted(trades, key=spot_source_sort_key):
        projection.apply_trade(trade)
    return projection


def spot_source_sort_key(source) -> tuple:
    """Order signed Spot trades by Binance's numeric id within one millisecond."""
    symbol = str(getattr(source, "symbol", "") or "").strip().upper()
    trade_id = getattr(source, "trade_id", None)
    if isinstance(trade_id, str) and trade_id.isdigit():
        return (
            source.event_time_ms, symbol, 0, int(trade_id),
            str(source.venue_identity),
        )
    return (
        source.event_time_ms, symbol, 1, 0, str(source.venue_identity),
    )


def spot_trade_journal_events(
    trade, *, fee_disposal_pnl: Decimal | None = None,
    quote_disposal_pnl: Decimal | None = None,
) -> tuple[JournalEvent, ...]:
    direction = Decimal("1") if trade.is_buyer else Decimal("-1")
    if trade.quote_asset == "USDT":
        quote_value = trade.quote_quantity
    else:
        quote_value = getattr(trade, "quote_usdt_value", None)
        if (
            quote_value is None
            or getattr(trade, "quote_valuation_time_ms", None)
            != trade.event_time_ms
            or not getattr(trade, "quote_valuation_hash", None)
        ):
            return ()
    quote_amount = -direction * quote_value
    base_amount = direction * trade.quantity
    components = [
        ("quote", "USDT", quote_amount, "UNATTRIBUTED"),
        ("base", trade.base_asset, base_amount, "UNATTRIBUTED"),
    ]
    if trade.quote_asset != "USDT":
        components.append((
            "quote_native", trade.quote_asset,
            -direction * trade.quote_quantity, "UNATTRIBUTED",
        ))
        if trade.is_buyer:
            if quote_disposal_pnl is None:
                raise ValueError(
                    "non-USDT quote journal requires exact WAC disposal economics"
                )
            components.append((
                "quote_disposal", "USDT", quote_disposal_pnl,
                "REALIZED_PNL",
            ))
    if trade.commission:
        components.append(("fee", trade.commission_asset, -trade.commission, "COMMISSION"))
        if trade.commission_asset != "USDT":
            quote_value = spot_fee_usdt_value(trade)
            if quote_value is None:
                raise ValueError("non-USDT fee lacks exact contemporaneous valuation")
            components.append(("fee_value", "USDT", -quote_value, "COMMISSION"))
        if trade.commission_asset not in {trade.base_asset, trade.quote_asset}:
            if fee_disposal_pnl is None:
                raise ValueError(
                    "third-asset fee journal requires exact WAC disposal economics"
                )
            components.append((
                "fee_disposal", "USDT", fee_disposal_pnl, "REALIZED_PNL",
            ))
    events = []
    for suffix, asset, amount, component in components:
        identity = f"{trade.venue_identity}:{suffix}"
        events.append(
            JournalEvent(
                idempotency_key=f"venue:{identity}", event_type=component,
                currency="USDT", asset=asset, amount=amount,
                event_time_ms=trade.event_time_ms, source_identity=trade.venue_identity,
                source_payload_hash=trade.raw_payload_hash,
                postings=(Posting("HOUSE", HOUSE_UNATTRIBUTED, component, amount, "USDT", asset),),
            )
        )
    return tuple(events)


def spot_fee_usdt_value(trade) -> Decimal | None:
    """Return only a contemporaneous exact USDT value for a Spot fee."""
    if not trade.commission:
        return Decimal("0")
    if trade.commission_asset == "USDT":
        return trade.commission
    if trade.commission_asset == trade.base_asset:
        quote_value = (
            trade.quote_quantity
            if trade.quote_asset == "USDT"
            else getattr(trade, "quote_usdt_value", None)
        )
        if quote_value is None or trade.quote_quantity <= 0 or trade.price <= 0:
            return None
        value = trade.commission * trade.price * quote_value / trade.quote_quantity
    elif trade.commission_asset == trade.quote_asset:
        quote_value = getattr(trade, "quote_usdt_value", None)
        if quote_value is None or trade.quote_quantity <= 0:
            return None
        value = trade.commission * quote_value / trade.quote_quantity
    else:
        value = getattr(trade, "commission_quote_value", None)
        if (
            value is None
            or getattr(trade, "commission_valuation_time_ms", None)
            != trade.event_time_ms
            or not getattr(trade, "commission_valuation_hash", None)
        ):
            return None
    _decimal_text(value)
    return value if value >= 0 else None


def spot_strategy_realized_journal_event(trade, amount: Decimal) -> JournalEvent:
    """Return the source-backed Spot WAC realized result for later reclassification."""
    _decimal_text(amount)
    identity = f"{trade.venue_identity}:strategy_realized"
    return JournalEvent(
        idempotency_key=f"venue:{identity}",
        event_type="TRADE_REALIZED_PNL", currency="USDT", asset="USDT",
        amount=amount, event_time_ms=trade.event_time_ms,
        source_identity=trade.venue_identity,
        source_payload_hash=trade.raw_payload_hash,
        postings=(Posting(
            "HOUSE", HOUSE_UNATTRIBUTED, "TRADE_REALIZED_PNL", amount,
            "USDT", "USDT",
        ),),
    )


def spot_source_expected_journal_keys(source) -> tuple[str, ...]:
    """Return the exact journal child identities required by one raw source."""
    if not hasattr(source, "is_buyer"):
        return (f"venue:{source.venue_identity}",)
    suffixes = ["quote", "base"]
    if source.quote_asset != "USDT":
        suffixes.append("quote_native")
        if source.is_buyer:
            suffixes.append("quote_disposal")
    if source.commission:
        suffixes.append("fee")
        if source.commission_asset != "USDT":
            suffixes.append("fee_value")
        if source.commission_asset not in {
            source.base_asset, source.quote_asset,
        }:
            suffixes.append("fee_disposal")
    return tuple(
        f"venue:{source.venue_identity}:{suffix}" for suffix in suffixes
    )
