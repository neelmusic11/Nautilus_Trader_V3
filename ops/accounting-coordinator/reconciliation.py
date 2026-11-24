"""Exact Futures and Spot conservation checks for Phase 2."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable, Mapping

from ledger import (
    JournalEvent,
    SpotProjection,
    futures_realized_total,
    post_baseline_economic_events,
)


USDT_BLOCK_THRESHOLD = Decimal("0.001")


@dataclass(frozen=True)
class FuturesReconciliation:
    expected_wallet: Decimal
    observed_wallet: Decimal
    wallet_difference: Decimal
    expected_margin_balance: Decimal
    observed_margin_balance: Decimal
    margin_difference: Decimal
    status: str
    blocked: bool
    asset_differences: dict[str, Decimal]


def reconcile_futures(
    *, baseline_wallet: Decimal, journal_events: Iterable[JournalEvent],
    observed_wallet: Decimal, unrealized_pnl: Decimal,
    observed_margin_balance: Decimal,
    opening_assets: Mapping[str, Decimal] | None = None,
    observed_assets: Mapping[str, Decimal] | None = None,
) -> FuturesReconciliation:
    events = tuple(journal_events)
    effective = post_baseline_economic_events(events)
    futures_realized_total(events)  # validate/derive headline independently
    usdt_wallet_economics = sum(
        (
            event.amount
            for event in effective
            if event.currency == "USDT" and event.asset == "USDT"
        ),
        Decimal("0"),
    )
    expected_wallet = baseline_wallet + usdt_wallet_economics
    expected_margin = expected_wallet + unrealized_pnl
    wallet_difference = observed_wallet - expected_wallet
    margin_difference = observed_margin_balance - expected_margin
    reconcile_native = opening_assets is not None or observed_assets is not None
    opening_assets = opening_assets or {}
    observed_assets = observed_assets or {}
    native_assets = sorted(
        set(opening_assets) | set(observed_assets) | {
            event.asset for event in effective if event.asset != "USDT"
        }
    ) if reconcile_native else []
    asset_differences = {
        asset: observed_assets.get(asset, Decimal("0")) - (
            opening_assets.get(asset, Decimal("0"))
            + sum(
                (event.amount for event in effective if event.asset == asset),
                Decimal("0"),
            )
        )
        for asset in native_assets
    }
    blocked = (
        abs(wallet_difference) >= USDT_BLOCK_THRESHOLD
        or abs(margin_difference) >= USDT_BLOCK_THRESHOLD
        or any(difference != 0 for difference in asset_differences.values())
    )
    return FuturesReconciliation(
        expected_wallet, observed_wallet, wallet_difference,
        expected_margin, observed_margin_balance, margin_difference,
        "BROKEN" if blocked else "HEALTHY", blocked, asset_differences,
    )


@dataclass(frozen=True)
class SpotReconciliation:
    expected_usdt: Decimal
    observed_usdt: Decimal
    usdt_difference: Decimal
    asset_differences: dict[str, Decimal]
    status: str
    blocked: bool


def reconcile_spot(
    *, opening_usdt: Decimal, opening_assets: Mapping[str, Decimal],
    projection: SpotProjection, observed_usdt: Decimal,
    observed_assets: Mapping[str, Decimal],
) -> SpotReconciliation:
    expected_usdt = opening_usdt + projection.usdt_cash_change
    usdt_difference = observed_usdt - expected_usdt
    assets = sorted(
        set(opening_assets) | set(observed_assets) | set(projection._inventory)
    )
    differences = {
        asset: observed_assets.get(asset, Decimal("0"))
        - (opening_assets.get(asset, Decimal("0")) + projection.asset_change(asset))
        for asset in assets
    }
    blocked = abs(usdt_difference) >= USDT_BLOCK_THRESHOLD or any(
        difference != 0 for difference in differences.values()
    )
    return SpotReconciliation(
        expected_usdt, observed_usdt, usdt_difference, differences,
        "BROKEN" if blocked else "HEALTHY", blocked,
    )
