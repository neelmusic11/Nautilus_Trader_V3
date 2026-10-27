"""Immutable exact-value models for Binance accounting observations."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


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


@dataclass(frozen=True)
class SpotAssetBalance:
    asset: str
    free: Decimal
    locked: Decimal


@dataclass(frozen=True)
class SpotAccountObservation:
    source: str
    asset: str
    usdt_free: Decimal
    usdt_locked: Decimal
    inventory: tuple[SpotAssetBalance, ...]
    source_event_time_ms: int
    fetched_at_ms: int
    raw_payload_hash: str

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
