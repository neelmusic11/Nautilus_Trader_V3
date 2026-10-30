"""Immutable exact-value models for Binance accounting observations."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class SignedOpenOrderEvidence:
    """Normalized identity and exact quantities from one signed open-order row."""

    symbol: str
    client_order_id: str
    venue_order_id: str
    side: str
    position_side: str
    status: str
    original_quantity: Decimal | None
    executed_quantity: Decimal | None
    close_position: bool = False


@dataclass(frozen=True)
class SignedFuturesPositionEvidence:
    """Normalized exact position identity from the signed Futures account row."""

    symbol: str
    position_side: str
    quantity: Decimal
    leverage: Decimal | None = None
    margin_mode: str | None = None


@dataclass(frozen=True)
class FuturesAccountObservation:
    """Signed account snapshot whose source time is USDT assets[].updateTime."""

    source: str
    asset: str
    wallet_balance: Decimal
    total_margin_balance: Decimal
    total_unrealized_profit: Decimal
    available_balance: Decimal
    account_mode: str
    position_mode: str
    single_asset_eligible: bool
    source_event_time_ms: int
    fetched_at_ms: int
    raw_payload_hash: str
    open_orders: tuple[SignedOpenOrderEvidence, ...] = ()
    positions: tuple[SignedFuturesPositionEvidence, ...] = ()


@dataclass(frozen=True)
class SpotAssetBalance:
    asset: str
    free: Decimal
    locked: Decimal


@dataclass(frozen=True)
class SpotAccountObservation:
    account_uid: int
    source: str
    asset: str
    usdt_free: Decimal
    usdt_locked: Decimal
    inventory: tuple[SpotAssetBalance, ...]
    source_event_time_ms: int
    fetched_at_ms: int
    raw_payload_hash: str
    open_orders: tuple[SignedOpenOrderEvidence, ...] = ()

    @property
    def total_usdt_cash(self) -> Decimal:
        """Return the wallet/display baseline; locked USDT is not deployable."""
        return self.usdt_free + self.usdt_locked


@dataclass(frozen=True)
class FuturesIncomeEvent:
    source: str
    account_namespace: str
    income_type: str
    asset: str
    symbol: str | None
    venue_transaction_id: str
    venue_identity: str
    event_time_ms: int
    fetched_at_ms: int
    amount: Decimal
    raw_payload_hash: str
    venue_trade_id: str | None = None


@dataclass(frozen=True)
class FuturesFundingRateEvent:
    """Unsigned public funding-rate evidence at one Binance funding time."""

    source: str
    symbol: str
    venue_identity: str
    event_time_ms: int
    fetched_at_ms: int
    funding_rate: Decimal
    raw_payload_hash: str


@dataclass(frozen=True)
class SpotTradeEvent:
    source: str
    account_namespace: str
    symbol: str
    base_asset: str
    quote_asset: str
    trade_id: str
    order_id: str
    venue_identity: str
    event_time_ms: int
    fetched_at_ms: int
    is_buyer: bool
    is_maker: bool
    quantity: Decimal
    quote_quantity: Decimal
    price: Decimal
    commission: Decimal
    commission_asset: str
    raw_payload_hash: str
    quote_usdt_value: Decimal | None = None
    quote_valuation_time_ms: int | None = None
    quote_valuation_hash: str | None = None
    quote_valuation_payload: tuple[dict, ...] | None = None
    commission_quote_value: Decimal | None = None
    commission_valuation_time_ms: int | None = None
    commission_valuation_hash: str | None = None
    commission_valuation_payload: tuple[dict, ...] | None = None


@dataclass(frozen=True)
class BinanceCashflowEvent:
    source: str
    account_namespace: str
    event_type: str
    asset: str
    amount: Decimal
    venue_transaction_id: str
    venue_identity: str
    event_time_ms: int
    fetched_at_ms: int
    raw_payload_hash: str
    status: str
    is_settled: bool
    is_pending: bool = False
    transfer_type: str | None = None
    principal_amount: Decimal | None = None
    transaction_fee: Decimal = Decimal("0")
