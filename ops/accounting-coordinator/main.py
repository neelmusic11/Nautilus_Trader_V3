"""Single-writer, read-only Binance accounting observation coordinator."""
from __future__ import annotations

import argparse
import logging
import os
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import psycopg2

from nui.sdk.accounting_types import SpotAccountObservation
from nui.sdk.dsn import resolve_dsn
from nui.sdk.settings import get_settings
from nui.sdk.risk_calendar import (
    journal_baseline_amount, risk_day_for_instant, validate_iana_timezone,
)
from nui.sdk.venue_binance import (
    BinanceRateLimitError,
    accounting_binance_environment_identity,
    fetch_accounting_deposit_events as fetch_deposit_events,
    fetch_accounting_futures_account_observation as fetch_futures_account_observation,
    fetch_accounting_futures_funding_rate_events as fetch_futures_funding_rate_events,
    fetch_accounting_futures_income_events as fetch_futures_income_events,
    fetch_accounting_internal_transfer_events as fetch_internal_transfer_events,
    fetch_accounting_spot_account_observation as fetch_spot_account_observation,
    fetch_accounting_spot_symbol_universe as fetch_spot_symbol_universe,
    fetch_accounting_spot_trade_events as fetch_spot_trade_events,
    fetch_accounting_withdrawal_events as fetch_withdrawal_events,
    resolve_accounting_binance_runtime,
    _subtract_calendar_months_ms,
)
from repository import ActiveEpoch, AccountingRepository
from ledger import (
    SpotProjection, cashflow_journal_event,
    effective_original_event_keys,
    futures_income_journal_event, rebuild_projection, spot_trade_journal_events,
    spot_fee_usdt_value,
    spot_source_sort_key,
    spot_strategy_realized_journal_event,
    spot_source_expected_journal_keys,
)
from reconciliation import reconcile_futures, reconcile_spot
from attribution import (
    AttributionUnavailable,
    FillEvidence,
    FundingLeg,
    attribute_fill,
    attribute_funding,
    attribute_spot_economic_event,
    attribution_readiness,
)


log = logging.getLogger("accounting_coordinator")
POLL_INTERVAL_SECONDS = 5.0
DEFAULT_INCOME_OVERLAP_MS = 5 * 60 * 1000
DEFAULT_STALE_AFTER_MS = 30 * 1000
DEFAULT_SPOT_OVERLAP_MS = 5 * 60 * 1000
SPOT_CASH_REQUEST_WINDOW_MS = 90 * 24 * 60 * 60 * 1000 - 1
MAX_SPOT_SYMBOLS_PER_CYCLE = 10
MAX_FUNDING_RATE_BACKFILL_PER_CYCLE = 100
SPOT_UNIVERSE_REFRESH_MS = 5 * 60 * 1000
HEALTH_PATH = Path("/tmp/accounting_coordinator_health")


def _canonical_binance_instrument_id(symbol: str | None, *, futures: bool) -> str:
    value = str(symbol or "").strip().upper()
    if not value or not value.isalnum():
        return ""
    return f"{value}{'-PERP' if futures else ''}.BINANCE"


def _fetch_and_persist_funding_rate_backfill(
    *, repository, pool_id: str, epoch_id: str, requests, fetch,
) -> None:
    """Persist each successful unsigned rate before attempting the next request."""
    for symbol, funding_time in requests:
        fetched = fetch(
            symbol=symbol, start_time_ms=funding_time,
            end_time_ms=funding_time,
        )
        if fetched:
            repository.persist_funding_rate_batch(
                pool_id=pool_id, epoch_id=epoch_id, events=fetched,
            )


def _append_exact_fill_attributions(
    *, repository, epoch_id: str, durable_sources, incremental,
) -> None:
    """Append only exact trade -> fill -> ENTRY_INTENT reclassifications."""
    if not hasattr(repository, "load_exact_fill_evidence"):
        return
    current = tuple(repository.load_journal_events(epoch_id))
    journal_keys = {event.idempotency_key for event in current}
    already_reclassified = {
        event.reclassifies_identity
        for event in current
        if event.reclassifies_identity is not None
    }
    for source in durable_sources:
        venue_trade_id = getattr(source, "venue_trade_id", None)
        if source.income_type not in {"REALIZED_PNL", "COMMISSION"} or not venue_trade_id:
            continue
        original = futures_income_journal_event(source)
        if (
            original.idempotency_key not in journal_keys
            or original.idempotency_key in already_reclassified
        ):
            continue
        evidence_row = repository.load_exact_fill_evidence(
            epoch_id=epoch_id,
            instrument_id=_canonical_binance_instrument_id(
                getattr(source, "symbol", None), futures=True,
            ),
            venue_trade_id=venue_trade_id,
            venue_order_id=None,
        )
        if evidence_row is None:
            continue
        try:
            attributed = attribute_fill(
                original,
                venue_trade_id=venue_trade_id,
                evidence=FillEvidence(**evidence_row),
            )
        except AttributionUnavailable as exc:
            log.info(
                "Strategy attribution remains HOUSE/UNATTRIBUTED for %s: %s",
                source.venue_identity, exc,
            )
            continue
        incremental.apply(attributed)
        repository.append_journal_event(
            epoch_id=epoch_id, source_event_id=None, event=attributed,
        )
        already_reclassified.add(original.idempotency_key)


def _append_exact_funding_attributions(
    *, repository, epoch_id: str, durable_sources, incremental,
) -> None:
    """Append funding only from a complete exact-time signed-leg snapshot."""
    if (
        not hasattr(repository, "load_exact_funding_legs")
        or not hasattr(repository, "load_exact_funding_rate")
    ):
        return
    current = tuple(repository.load_journal_events(epoch_id))
    journal_keys = {event.idempotency_key for event in current}
    already_reclassified = {
        event.reclassifies_identity
        for event in current
        if event.reclassifies_identity is not None
    }
    for source in durable_sources:
        if source.income_type != "FUNDING_FEE" or not source.symbol:
            continue
        original = futures_income_journal_event(source)
        if (
            original.idempotency_key not in journal_keys
            or original.idempotency_key in already_reclassified
        ):
            continue
        leg_rows = repository.load_exact_funding_legs(
            epoch_id=epoch_id,
            symbol=source.symbol,
            event_time_ms=source.event_time_ms,
        )
        if leg_rows is None:
            continue
        funding_rate = repository.load_exact_funding_rate(
            epoch_id=epoch_id, symbol=source.symbol,
            event_time_ms=source.event_time_ms,
        )
        if funding_rate is None:
            continue
        try:
            attributed = attribute_funding(
                original, legs=tuple(FundingLeg(**row) for row in leg_rows),
                funding_rate=funding_rate,
            )
        except AttributionUnavailable as exc:
            log.info(
                "Funding attribution remains HOUSE/UNATTRIBUTED for %s: %s",
                source.venue_identity, exc,
            )
            continue
        incremental.apply(attributed)
        repository.append_journal_event(
            epoch_id=epoch_id, source_event_id=None, event=attributed,
        )
        already_reclassified.add(original.idempotency_key)


def _append_exact_spot_attributions(
    *, repository, epoch_id: str, trades, incremental,
) -> tuple[str, ...]:
    """Append owned Spot lots and zero-net realized/direct-fee attribution."""
    materialized = tuple(trades)
    unresolved = {trade.venue_identity for trade in materialized}
    if not all(hasattr(repository, name) for name in (
        "load_exact_fill_evidence", "record_strategy_spot_buy_lot",
        "consume_strategy_spot_lots",
    )):
        return tuple(sorted(unresolved))
    current = tuple(repository.load_journal_events(epoch_id))
    by_key = {event.idempotency_key: event for event in current}
    attributed_roots = {
        event.reclassifies_identity for event in current
        if event.reclassifies_identity is not None
    }
    for trade in sorted(materialized, key=spot_source_sort_key):
        evidence = repository.load_exact_fill_evidence(
            epoch_id=epoch_id,
            instrument_id=_canonical_binance_instrument_id(
                trade.symbol, futures=False,
            ),
            venue_trade_id=trade.trade_id,
            venue_order_id=trade.order_id,
        )
        if evidence is None or evidence["venue_order_id"] != trade.order_id:
            continue
        quote_value = (
            trade.quote_quantity if trade.quote_asset == "USDT"
            else trade.quote_usdt_value
        )
        if quote_value is None:
            continue
        try:
            if trade.is_buyer:
                received = trade.quantity - (
                    trade.commission
                    if trade.commission_asset == trade.base_asset
                    else Decimal("0")
                )
                # Lots retain gross trade cost.  Direct commission is a
                # separate journal component and is reclassified below, so
                # folding it into basis would charge the strategy twice.
                cost = quote_value
                if trade.commission_asset == trade.base_asset:
                    fee_value = spot_fee_usdt_value(trade)
                    if fee_value is None or fee_value > cost:
                        continue
                    cost -= fee_value
                repository.record_strategy_spot_buy_lot(
                    epoch_id=epoch_id, trade=trade, evidence=evidence,
                    cost_amount=cost, base_quantity=received,
                )
            else:
                removed = trade.quantity + (
                    trade.commission
                    if trade.commission_asset == trade.base_asset
                    else Decimal("0")
                )
                sold_cost = repository.consume_strategy_spot_lots(
                    epoch_id=epoch_id, trade=trade, evidence=evidence,
                    base_quantity=removed,
                )
                # Keep realized trading PnL gross of direct commission; the
                # exact fee event is attributed independently below.
                net_proceeds = quote_value
                if trade.commission_asset == trade.base_asset:
                    fee_value = spot_fee_usdt_value(trade)
                    if fee_value is None:
                        continue
                    # The DB consumes both the sold quantity and the native
                    # fee. Add its exact contemporaneous value back to gross
                    # realized PnL; the direct fee event is posted separately.
                    net_proceeds += fee_value
                realized = spot_strategy_realized_journal_event(
                    trade, net_proceeds-sold_cost,
                )
                if realized.idempotency_key not in by_key:
                    incremental.apply(realized)
                    repository.append_journal_event(
                        epoch_id=epoch_id,
                        # The Phase-2 base leg owns the unique direct source
                        # FK. Migration 014's insert trigger attaches this
                        # economic sibling to the same immutable Spot source.
                        source_event_id=None,
                        event=realized,
                    )
                    by_key[realized.idempotency_key] = realized
                if realized.idempotency_key not in attributed_roots:
                    reclassified = attribute_spot_economic_event(
                        realized, strategy_id=evidence["strategy_id"],
                    )
                    incremental.apply(reclassified)
                    repository.append_journal_event(
                        epoch_id=epoch_id, source_event_id=None,
                        event=reclassified,
                    )
                    attributed_roots.add(realized.idempotency_key)
        except Exception as exc:
            log.info(
                "Spot strategy attribution remains HOUSE/UNATTRIBUTED for %s: %s",
                trade.venue_identity, exc,
            )
            continue

        fee_suffix = None
        if trade.commission and trade.commission_asset == "USDT":
            fee_suffix = "fee"
        elif trade.commission and spot_fee_usdt_value(trade) is not None:
            fee_suffix = "fee_value"
        if fee_suffix is None:
            if not trade.commission:
                unresolved.discard(trade.venue_identity)
            continue
        fee_key = f"venue:{trade.venue_identity}:{fee_suffix}"
        fee_event = by_key.get(fee_key)
        if fee_event is None or fee_key in attributed_roots:
            if fee_key in attributed_roots:
                unresolved.discard(trade.venue_identity)
            continue
        try:
            reclassified_fee = attribute_spot_economic_event(
                fee_event, strategy_id=evidence["strategy_id"],
            )
        except AttributionUnavailable:
            continue
        incremental.apply(reclassified_fee)
        repository.append_journal_event(
            epoch_id=epoch_id, source_event_id=None, event=reclassified_fee,
        )
        attributed_roots.add(fee_key)
        unresolved.discard(trade.venue_identity)
    return tuple(sorted(unresolved))


def _initialize_risk_timezone(repository, configured_timezone: str) -> str:
    binding = repository.initialize_risk_timezone(configured_timezone)
    persisted_timezone = validate_iana_timezone(binding["risk_timezone"])
    if persisted_timezone != configured_timezone:
        log.warning(
            "Configured RISK_TIMEZONE=%s differs from persisted %s; "
            "using the protected persisted calendar without mutation",
            configured_timezone, persisted_timezone,
        )
    return persisted_timezone


def _spot_trade_valuation_complete(trade) -> bool:
    if trade.quote_asset != "USDT" and (
        trade.quote_usdt_value is None
        or trade.quote_valuation_time_ms != trade.event_time_ms
        or not trade.quote_valuation_hash
    ):
        return False
    return not (
        trade.commission
        and trade.commission_asset not in {trade.base_asset, trade.quote_asset}
        and (
            trade.commission_quote_value is None
            or trade.commission_valuation_time_ms != trade.event_time_ms
            or not trade.commission_valuation_hash
        )
    )


def _requires_spot_opening_evidence(error: ValueError) -> bool:
    message = str(error)
    return message.endswith((
        "exceeds explained inventory",
        "requires exact basis evidence",
    )) or message.startswith("spot sale requires exact basis evidence")


class ObservationCoordinator:
    def __init__(
        self,
        *,
        repository,
        account_namespace: str,
        pool_key: str,
        fetch_account=fetch_futures_account_observation,
        fetch_account_identity=fetch_spot_account_observation,
        fetch_income=fetch_futures_income_events,
        fetch_funding_rates=fetch_futures_funding_rate_events,
        clock_ms=lambda: int(time.time() * 1000),
        income_overlap_ms: int = DEFAULT_INCOME_OVERLAP_MS,
        stale_after_ms: int = DEFAULT_STALE_AFTER_MS,
        ledger_mode: str | None = None,
        pool_kind: str = "FUTURES",
        risk_timezone: str = "UTC",
        strategy_accounting_mode: str = "off",
    ):
        self.repository = repository
        self.account_namespace = account_namespace
        self.pool_key = pool_key
        self.fetch_account = fetch_account
        self.fetch_account_identity = fetch_account_identity
        self.fetch_income = fetch_income
        self.fetch_funding_rates = fetch_funding_rates
        self.clock_ms = clock_ms
        self.income_overlap_ms = income_overlap_ms
        self.stale_after_ms = stale_after_ms
        if ledger_mode not in {None, "shadow", "active"}:
            raise ValueError("invalid accounting ledger mode")
        if pool_kind not in {"FUTURES", "SPOT"}:
            raise ValueError("invalid accounting pool kind")
        self.ledger_mode = ledger_mode
        self.pool_kind = pool_kind
        self.risk_timezone = validate_iana_timezone(risk_timezone)
        if strategy_accounting_mode not in {"off", "shadow", "display"}:
            raise ValueError("invalid strategy accounting mode")
        self.strategy_accounting_mode = strategy_accounting_mode
        self._risk_timezone_initialized = False
        self._leader = False
        self._cycle_settlement_effective_status = None
        self._cycle_settlement_block_reason = None

    def _publish(self, state, pool_id=None, epoch_id=None, reason=None, **evidence):
        self.repository.publish_component_state(
            state=state, pool_id=pool_id, epoch_id=epoch_id, reason=reason,
            **evidence,
        )

    def _degraded(self, pool_id, pool_state, reason, epoch_id=None):
        settlement_status = self._cycle_settlement_effective_status
        settlement_reason = self._cycle_settlement_block_reason
        self.repository.mark_pool_state(
            pool_id,
            (
                "STALE" if settlement_status == "STALE"
                else "INELIGIBLE" if settlement_reason is not None
                else pool_state
            ),
            settlement_reason or reason,
        )
        self._publish(
            "DEGRADED", pool_id=pool_id, epoch_id=epoch_id, reason=reason,
            strategy_display_eligible=(
                False if settlement_reason is not None else None
            ),
            strategy_display_block_reason=settlement_reason,
        )
        return "stale"

    def run_once(self) -> str:
        self._cycle_settlement_effective_status = None
        self._cycle_settlement_block_reason = None
        if not self._leader:
            self._leader = self.repository.try_acquire_leader(self.pool_key)
        if not self._leader:
            return "follower"
        if not self._risk_timezone_initialized:
            self.risk_timezone = _initialize_risk_timezone(
                self.repository, self.risk_timezone,
            )
            self._risk_timezone_initialized = True

        if self.ledger_mode is not None and self.pool_kind == "FUTURES":
            existing_pool_id = self.repository.pool_id(self.pool_key)
            existing_epoch = (
                self.repository.active_epoch(existing_pool_id)
                if existing_pool_id is not None else None
            )
            if existing_pool_id is not None and existing_epoch is not None:
                expiry = (
                    self.repository.materialize_futures_source_settlement_expiry(
                        pool_id=existing_pool_id, epoch_id=existing_epoch.id,
                    )
                )
                if expiry is not None and expiry.effective_status != "HEALTHY":
                    self._cycle_settlement_effective_status = (
                        expiry.effective_status
                    )
                    self._cycle_settlement_block_reason = (
                        expiry.block_reason
                        or "Futures source settlement unavailable"
                    )
                    self.repository.mark_pool_state(
                        existing_pool_id,
                        (
                            "STALE"
                            if expiry.effective_status == "STALE"
                            else "INELIGIBLE"
                        ),
                        self._cycle_settlement_block_reason,
                    )

        observation = self.fetch_account()
        if observation is None:
            pool_id = (
                self.repository.pool_id(self.pool_key)
                if hasattr(self.repository, "pool_id") else None
            )
            return self._degraded(
                pool_id, "STALE", "account observation unavailable"
            )

        identity = self.fetch_account_identity()
        if not isinstance(identity, SpotAccountObservation):
            pool_id = (
                self.repository.pool_id(self.pool_key)
                if hasattr(self.repository, "pool_id") else None
            )
            return self._degraded(
                pool_id, "STALE", "signed Binance account identity unavailable"
            )
        observed_at_ms = self.clock_ms()
        identity_age_ms = observed_at_ms - identity.fetched_at_ms
        if identity_age_ms < -1_000 or identity_age_ms > self.stale_after_ms:
            pool_id = (
                self.repository.pool_id(self.pool_key)
                if hasattr(self.repository, "pool_id") else None
            )
            return self._degraded(
                pool_id, "STALE", "signed Binance account identity stale"
            )

        pool_id = self.repository.ensure_pool(
            pool_key=self.pool_key,
            account_namespace=self.account_namespace,
            observation=observation,
            account_uid=identity.account_uid,
        )
        epoch = self.repository.active_epoch(pool_id)
        observed_epoch = epoch
        epoch_id = epoch.id if isinstance(epoch, ActiveEpoch) else (
            str(epoch) if epoch is not None else None
        )

        if observation.asset != "USDT":
            self.repository.persist_account_snapshot(
                pool_id, epoch_id, observation, freshness_state="MISSING"
            )
            return self._degraded(
                pool_id, "INELIGIBLE", "USDT asset row unproven", epoch_id
            )
        if not observation.single_asset_eligible or observation.account_mode != "single_asset":
            self.repository.persist_account_snapshot(
                pool_id, epoch_id, observation, freshness_state="INVALID_MODE"
            )
            return self._degraded(
                pool_id, "INELIGIBLE", "single-asset mode unproven", epoch_id
            )
        observation_age_ms = observed_at_ms - observation.fetched_at_ms
        if observation_age_ms < -1_000 or observation_age_ms > self.stale_after_ms:
            self.repository.persist_account_snapshot(
                pool_id, epoch_id, observation, freshness_state="STALE"
            )
            return self._degraded(
                pool_id, "STALE", "account observation stale", epoch_id
            )

        ledger_ready = False
        if self.ledger_mode is not None:
            epoch = self.repository.approved_active_epoch(
                pool_id, pool_kind="FUTURES"
            )
            if (
                epoch is None
                and isinstance(observed_epoch, ActiveEpoch)
                and observed_epoch.state == "RECONSTRUCTING"
            ):
                epoch = self.repository.reconstructing_epoch(
                    pool_id, pool_kind="FUTURES"
                )
            ledger_ready = epoch is not None
        if not ledger_ready:
            if (
                self.ledger_mode is not None
                and isinstance(observed_epoch, ActiveEpoch)
                and observed_epoch.state != "RECONSTRUCTING"
            ):
                self.repository.persist_account_snapshot(
                    pool_id, observed_epoch.id, observation,
                    freshness_state="RECONSTRUCTING",
                )
                return self._degraded(
                    pool_id, "INELIGIBLE",
                    "active epoch lacks approved ledger evidence",
                    observed_epoch.id,
                )
            epoch = self.repository.ensure_approved_epoch(pool_id)
            if self.ledger_mode == "shadow":
                ledger_ready = True
        epoch_id = epoch.id

        cutoff = epoch.cutoff_at if isinstance(epoch, ActiveEpoch) else None

        snapshot_id = self.repository.persist_account_snapshot(
            pool_id, epoch_id, observation, freshness_state="FRESH"
        )

        watermark = self.repository.income_watermark(pool_id, epoch_id)
        cutoff_ms = int(cutoff.timestamp() * 1000) if cutoff is not None else 0
        if watermark is not None:
            candidate_start_ms = (
                int(watermark.timestamp() * 1000) - self.income_overlap_ms
            )
        elif cutoff is not None:
            candidate_start_ms = cutoff_ms
        else:
            candidate_start_ms = self.clock_ms() - self.income_overlap_ms
        start_ms = max(0, cutoff_ms, candidate_start_ms)
        end_ms = self.clock_ms()
        covered_through = datetime.fromtimestamp(end_ms / 1000, tz=timezone.utc)
        events = self.fetch_income(
            account_namespace=self.account_namespace,
            start_time_ms=max(0, start_ms),
            end_time_ms=end_ms,
        )
        if events is None:
            return self._degraded(
                pool_id, "STALE", "income observation unavailable", epoch_id
            )
        events = [event for event in events if event.event_time_ms >= start_ms]

        self.repository.persist_income_batch(
            pool_id=pool_id,
            epoch_id=epoch_id,
            events=events,
            overlap_boundary=datetime.fromtimestamp(start_ms / 1000, tz=timezone.utc),
            covered_through=covered_through,
        )
        if self.strategy_accounting_mode != "off":
            if hasattr(
                self.repository, "load_unresolved_funding_rate_requests"
            ):
                funding_rate_requests = (
                    self.repository.load_unresolved_funding_rate_requests(
                        epoch_id,
                        limit=MAX_FUNDING_RATE_BACKFILL_PER_CYCLE,
                    )
                )
            else:
                funding_rate_requests = sorted({
                    (event.symbol, event.event_time_ms)
                    for event in events
                    if event.income_type == "FUNDING_FEE" and event.symbol
                })
            _fetch_and_persist_funding_rate_backfill(
                repository=self.repository, pool_id=pool_id, epoch_id=epoch_id,
                requests=funding_rate_requests, fetch=self.fetch_funding_rates,
            )
        attribution_status = None
        settlement_result = None
        if self.ledger_mode is not None and ledger_ready:
            if self.pool_kind != "FUTURES":
                raise RuntimeError("Spot pool requires the Spot coordinator adapter")
            baseline_wallet = epoch.baseline_wallet
            if snapshot_id is None:
                raise RuntimeError("signed account snapshot is required")
            durable_sources = tuple(
                self.repository.load_income_sources(epoch_id)
            )
            before = tuple(self.repository.load_journal_events(epoch_id))
            incremental = rebuild_projection(before)
            persisted_keys = {
                event.idempotency_key for event in before
                if event.event_type != "CORRECTION"
            }
            for source in durable_sources:
                journal_event = futures_income_journal_event(source)
                if journal_event.idempotency_key in persisted_keys:
                    continue
                incremental.apply(journal_event)
                self.repository.append_journal_event(
                    epoch_id=epoch_id,
                    source_event_id=source.source_event_id,
                    event=journal_event,
                )
                persisted_keys.add(journal_event.idempotency_key)
            if self.strategy_accounting_mode != "off":
                _append_exact_fill_attributions(
                    repository=self.repository,
                    epoch_id=epoch_id,
                    durable_sources=durable_sources,
                    incremental=incremental,
                )
                _append_exact_funding_attributions(
                    repository=self.repository,
                    epoch_id=epoch_id,
                    durable_sources=durable_sources,
                    incremental=incremental,
                )
            persisted_journal = tuple(self.repository.load_journal_events(epoch_id))
            if self.strategy_accounting_mode != "off":
                attribution_status = attribution_readiness(persisted_journal)
            rebuilt = rebuild_projection(persisted_journal)
            projection_verified = (
                incremental.canonical_bytes() == rebuilt.canonical_bytes()
            )
            if not projection_verified:
                raise RuntimeError("incremental and rebuilt ledger projections differ")
            if baseline_wallet is None:
                self.repository.mark_pool_state(
                    pool_id, "RECONSTRUCTING",
                    "immutable baseline evidence incomplete",
                )
                self._publish(
                    "RUNNING", pool_id=pool_id, epoch_id=epoch_id,
                    leader=True,
                    last_account_read_ms=observation.fetched_at_ms,
                    income_watermark_ms=end_ms,
                    lag_ms=max(0, end_ms - observation.fetched_at_ms),
                    strategy_display_eligible=(
                        False if attribution_status is not None else None
                    ),
                    strategy_display_block_reason=(
                        "immutable baseline evidence incomplete"
                        if attribution_status is not None else None
                    ),
                )
                return "leader"
            result = reconcile_futures(
                baseline_wallet=baseline_wallet,
                journal_events=persisted_journal,
                observed_wallet=observation.wallet_balance,
                unrealized_pnl=observation.total_unrealized_profit,
                observed_margin_balance=observation.total_margin_balance,
            )
            signed_readback_at = datetime.fromtimestamp(
                observation.fetched_at_ms / 1000, tz=timezone.utc
            )
            settlement_result = (
                self.repository.record_futures_reconciliation_with_settlement(
                    epoch_id=epoch_id, currency="USDT", asset="USDT",
                    source_snapshot_id=snapshot_id,
                    projection_assertion=result.expected_wallet,
                    source_fresh_at=signed_readback_at,
                    income_covered_through=covered_through,
                    requested_authorization=(
                        self.ledger_mode == "active" and epoch.state == "ACTIVE"
                    ),
                    projection_verified=projection_verified,
                )
            )
            reconciliation_id = settlement_result.reconciliation_run_id
            self.repository.sweep_expired_symbol_risk_configuration_leases(
                pool_key=self.pool_key,
            )
            self.repository.reconcile_symbol_risk_configuration_leases(
                pool_id=pool_id, epoch_id=epoch_id,
                signed_readback_at=signed_readback_at,
            )
            self.repository.reconcile_capital_reservations(
                pool_id=pool_id, epoch_id=epoch_id,
            )
            calendar_timezone = epoch.risk_timezone
            persisted_timezone = calendar_timezone
            if persisted_timezone and persisted_timezone != self.risk_timezone:
                log.warning(
                    "Configured RISK_TIMEZONE=%s differs from persisted %s; "
                    "the immutable epoch calendar remains %s",
                    self.risk_timezone, persisted_timezone, calendar_timezone,
                )
            window = risk_day_for_instant(
                datetime.fromtimestamp(
                    observation.fetched_at_ms / 1000, tz=timezone.utc
                ),
                calendar_timezone,
            )
            if hasattr(self.repository, "record_daily_baseline"):
                self.repository.record_daily_baseline(
                    epoch_id=epoch_id, risk_date=window.risk_date,
                    risk_timezone=calendar_timezone, currency="USDT", asset="USDT",
                    amount=journal_baseline_amount(
                        baseline_wallet, persisted_journal, window,
                    ),
                    reconciliation_run_id=reconciliation_id,
                )
            self.repository.mark_pool_state(
                pool_id,
                (
                    "ELIGIBLE" if settlement_result.effective_status == "HEALTHY"
                    else "STALE" if settlement_result.effective_status == "STALE"
                    else "INELIGIBLE"
                ),
                (
                    None
                    if settlement_result.effective_status == "HEALTHY"
                    else settlement_result.block_reason
                    or "Futures source settlement unavailable"
                ),
            )
        else:
            self.repository.mark_pool_state(
                pool_id, "RECONSTRUCTING", "approved reconstruction incomplete"
            )
        if attribution_status is None:
            strategy_display_eligible = None
            strategy_display_block_reason = None
        elif settlement_result is None:
            strategy_display_eligible = False
            strategy_display_block_reason = (
                "Futures source settlement unavailable"
            )
        elif settlement_result.effective_status != "HEALTHY":
            strategy_display_eligible = False
            strategy_display_block_reason = (
                settlement_result.block_reason
                or "Futures source settlement unavailable"
            )
        else:
            strategy_display_eligible = (
                attribution_status.authoritative_display_eligible
            )
            strategy_display_block_reason = attribution_status.block_reason
        self._publish(
            "RUNNING",
            pool_id=pool_id,
            epoch_id=epoch_id,
            leader=True,
            last_account_read_ms=observation.fetched_at_ms,
            income_watermark_ms=end_ms,
            lag_ms=max(0, end_ms - observation.fetched_at_ms),
            strategy_display_eligible=strategy_display_eligible,
            strategy_display_block_reason=strategy_display_block_reason,
        )
        return "leader"


class SpotObservationCoordinator:
    """Single-writer Spot evidence, journal, projection, and tie-out cycle."""

    def __init__(
        self, *, repository, account_namespace: str, pool_key: str,
        ledger_mode: str, markets: tuple[tuple[str, str, str], ...],
        fetch_account=fetch_spot_account_observation,
        fetch_trades=fetch_spot_trade_events,
        fetch_deposits=fetch_deposit_events,
        fetch_withdrawals=fetch_withdrawal_events,
        fetch_transfers=fetch_internal_transfer_events,
        fetch_symbol_universe=fetch_spot_symbol_universe,
        clock_ms=lambda: int(time.time() * 1000),
        stale_after_ms: int = DEFAULT_STALE_AFTER_MS,
        risk_timezone: str = "UTC",
        strategy_accounting_mode: str = "off",
        allow_unavailable_demo_cashflows: bool = False,
    ):
        if ledger_mode not in {"shadow", "active"} or not markets:
            raise ValueError("Spot accounting requires a ledger mode and markets")
        self.repository = repository
        self.account_namespace = account_namespace
        self.pool_key = pool_key
        self.ledger_mode = ledger_mode
        self.markets = markets
        self.fetch_account = fetch_account
        self.fetch_trades = fetch_trades
        self.fetch_deposits = fetch_deposits
        self.fetch_withdrawals = fetch_withdrawals
        self.fetch_transfers = fetch_transfers
        self.fetch_symbol_universe = fetch_symbol_universe
        self.clock_ms = clock_ms
        self.stale_after_ms = stale_after_ms
        self.risk_timezone = validate_iana_timezone(risk_timezone)
        if strategy_accounting_mode not in {"off", "shadow", "display"}:
            raise ValueError("invalid strategy accounting mode")
        self.strategy_accounting_mode = strategy_accounting_mode
        if type(allow_unavailable_demo_cashflows) is not bool:
            raise TypeError("allow_unavailable_demo_cashflows must be a bool")
        self.allow_unavailable_demo_cashflows = allow_unavailable_demo_cashflows
        self._risk_timezone_initialized = False
        self._leader = False
        self._symbol_universe = ()
        self._symbol_universe_fetched_at_ms: int | None = None

    def run_once(self) -> str:
        if not self._leader:
            self._leader = self.repository.try_acquire_leader(self.pool_key)
        if not self._leader:
            return "follower"
        if not self._risk_timezone_initialized:
            self.risk_timezone = _initialize_risk_timezone(
                self.repository, self.risk_timezone,
            )
            self._risk_timezone_initialized = True
        observation = self.fetch_account()
        if observation is None:
            return "stale"
        pool_id = self.repository.ensure_pool(
            pool_key=self.pool_key, account_namespace=self.account_namespace,
            observation=observation,
        )
        epoch = self.repository.approved_active_epoch(
            pool_id, pool_kind="SPOT"
        )
        active_epoch = self.repository.active_epoch(pool_id) if epoch is None else epoch
        if (
            epoch is None
            and active_epoch is None
            and self.ledger_mode == "shadow"
        ):
            epoch = self.repository.ensure_spot_reconstruction_epoch(pool_id)
            active_epoch = epoch
        if (
            epoch is None
            and active_epoch is not None
            and active_epoch.state == "RECONSTRUCTING"
        ):
            epoch = self.repository.reconstructing_epoch(
                pool_id, pool_kind="SPOT"
            )
        epoch_id = active_epoch.id if active_epoch is not None else None
        if self.clock_ms() - observation.fetched_at_ms > self.stale_after_ms:
            self.repository.persist_account_snapshot(
                pool_id, epoch_id, observation, freshness_state="STALE"
            )
            self.repository.mark_pool_state(pool_id, "STALE", "Spot snapshot stale")
            return "stale"
        if epoch is None:
            if active_epoch is not None and active_epoch.state != "RECONSTRUCTING":
                self.repository.persist_account_snapshot(
                    pool_id, epoch_id, observation,
                    freshness_state="RECONSTRUCTING",
                )
                self.repository.mark_pool_state(
                    pool_id, "INELIGIBLE",
                    "active Spot epoch lacks approved ledger evidence",
                )
                return "stale"
            self.repository.persist_account_snapshot(
                pool_id, epoch_id, observation, freshness_state="RECONSTRUCTING"
            )
            self.repository.mark_pool_state(
                pool_id, "RECONSTRUCTING", "approved active Spot epoch unavailable"
            )
            return "leader"
        snapshot_id = self.repository.persist_account_snapshot(
            pool_id, epoch_id, observation, freshness_state="FRESH"
        )
        baseline_usdt = epoch.baseline_wallet
        if snapshot_id is None:
            raise RuntimeError("Spot signed account snapshot is required")

        start_ms = int(epoch.cutoff_at.timestamp() * 1000)
        end_ms = self.clock_ms()
        if (
            self._symbol_universe_fetched_at_ms is None
            or end_ms - self._symbol_universe_fetched_at_ms
            >= SPOT_UNIVERSE_REFRESH_MS
        ):
            discovered = self.fetch_symbol_universe()
            if not discovered:
                raise RuntimeError("Spot symbol-universe coverage unavailable")
            self._symbol_universe = tuple(discovered)
            self._symbol_universe_fetched_at_ms = end_ms
        discovered_markets = {
            market[0]: (market[0], market[1], market[2])
            for market in self._symbol_universe
        }
        markets_by_symbol = {}
        if epoch.state == "RECONSTRUCTING" and not epoch.spot_symbol_registry:
            markets_by_symbol.update(discovered_markets)
        markets_by_symbol.update({
            market[0]: market for market in epoch.spot_symbol_registry
        })
        markets_by_symbol.update({
            market[0]: (market[0], market[1], market[2])
            for market in self.repository.spot_symbol_candidates(pool_id, epoch_id)
        })
        markets_by_symbol.update({
            market[0]: market for market in self.markets
        })
        watermarks = {
            endpoint: cursor
            for endpoint, cursor in self.repository.spot_watermarks(
                pool_id, epoch_id
            ).items()
            if cursor is not None and cursor >= epoch.cutoff_at
        }
        trade_prefix = "binance_spot:trades:"
        watermarked_symbols = {
            endpoint[len(trade_prefix):]
            for endpoint in watermarks
            if endpoint.startswith(trade_prefix) and len(endpoint) > len(trade_prefix)
        }
        missing_watermarked_symbols = sorted(
            watermarked_symbols - set(markets_by_symbol)
        )
        if missing_watermarked_symbols:
            raise RuntimeError(
                "Spot watermarked symbols lack durable market metadata: "
                + ",".join(missing_watermarked_symbols)
            )
        covered_assets = {
            asset
            for market in {
                **discovered_markets,
                **markets_by_symbol,
            }.values()
            for asset in (market[1], market[2])
        }
        uncovered_balances = sorted(
            balance.asset for balance in observation.inventory
            if balance.free + balance.locked != 0
            and balance.asset not in covered_assets
        )
        if uncovered_balances:
            raise RuntimeError(
                "Spot balance assets lack symbol-universe coverage: "
                + ",".join(uncovered_balances)
            )
        if (
            any(
                f"binance_spot:transfers:{transfer_type}" not in watermarks
                for transfer_type in ("MAIN_UMFUTURE", "UMFUTURE_MAIN")
            )
            and start_ms < _subtract_calendar_months_ms(end_ms, 6)
        ):
            raise RuntimeError("initial Spot transfer history exceeds retrievable horizon")
        coverage = {}
        trades = []
        ordered_markets = sorted(
            markets_by_symbol.values(),
            key=lambda market: (
                f"binance_spot:trades:{market[0]}" in watermarks,
                watermarks.get(f"binance_spot:trades:{market[0]}")
                or datetime.min.replace(tzinfo=timezone.utc),
                market[0],
            ),
        )
        selected_markets = ordered_markets[:MAX_SPOT_SYMBOLS_PER_CYCLE]
        for symbol, base_asset, quote_asset in selected_markets:
            endpoint = f"binance_spot:trades:{symbol}"
            watermark = watermarks.get(endpoint)
            window_start = (
                max(start_ms, int(watermark.timestamp() * 1000) - DEFAULT_SPOT_OVERLAP_MS)
                if watermark is not None else start_ms
            )
            covered_from = window_start
            while window_start <= end_ms:
                window_end = min(end_ms, window_start + 86_400_000)
                page = self.fetch_trades(
                    account_namespace=self.account_namespace, symbol=symbol,
                    base_asset=base_asset, quote_asset=quote_asset,
                    start_time_ms=window_start, end_time_ms=window_end,
                )
                if page is None:
                    raise RuntimeError("Spot trade evidence unavailable")
                trades.extend(page)
                if window_end == end_ms:
                    break
                window_start = window_end + 1
            coverage[endpoint] = (covered_from, end_ms)
        cashflows = []
        cashflow_evidence_incomplete = False
        for endpoint, fetcher in (
            ("binance_spot:deposits", self.fetch_deposits),
            ("binance_spot:withdrawals", self.fetch_withdrawals),
        ):
            watermark = watermarks.get(endpoint)
            cash_start = (
                max(start_ms, int(watermark.timestamp() * 1000) - DEFAULT_SPOT_OVERLAP_MS)
                if watermark is not None else start_ms
            )
            window_start = cash_start
            endpoint_rows = []
            endpoint_supported = True
            while window_start <= end_ms:
                window_end = min(
                    end_ms, window_start + SPOT_CASH_REQUEST_WINDOW_MS,
                )
                rows = fetcher(
                    account_namespace=self.account_namespace,
                    start_time_ms=window_start, end_time_ms=window_end,
                )
                if rows is None:
                    if not self.allow_unavailable_demo_cashflows:
                        raise RuntimeError("Spot cash-flow evidence unavailable")
                    log.warning(
                        "%s is unavailable in Binance demo; no coverage watermark recorded",
                        endpoint,
                    )
                    cashflow_evidence_incomplete = True
                    endpoint_supported = False
                    break
                cashflows.extend(rows)
                endpoint_rows.extend(rows)
                if window_end == end_ms:
                    break
                window_start = window_end + 1
            if not endpoint_supported:
                continue
            unsettled_times = [
                row.event_time_ms for row in endpoint_rows
                if getattr(row, "is_pending", False)
            ]
            coverage[endpoint] = (
                cash_start,
                min([end_ms, *unsettled_times]),
            )
        for transfer_type in ("MAIN_UMFUTURE", "UMFUTURE_MAIN"):
            endpoint = f"binance_spot:transfers:{transfer_type}"
            watermark = watermarks.get(endpoint)
            transfer_start = (
                max(start_ms, int(watermark.timestamp() * 1000) - DEFAULT_SPOT_OVERLAP_MS)
                if watermark is not None else start_ms
            )
            if watermark is None and transfer_start < _subtract_calendar_months_ms(end_ms, 6):
                raise RuntimeError("initial Spot transfer history exceeds retrievable horizon")
            rows = self.fetch_transfers(
                account_namespace=self.account_namespace,
                transfer_type=transfer_type,
                start_time_ms=transfer_start, end_time_ms=end_ms,
            )
            if rows is None:
                if not self.allow_unavailable_demo_cashflows:
                    raise RuntimeError("Spot transfer evidence unavailable")
                log.warning(
                    "%s is unavailable in Binance demo; no coverage watermark recorded",
                    endpoint,
                )
                cashflow_evidence_incomplete = True
                continue
            cashflows.extend(rows)
            unsettled_times = [
                row.event_time_ms for row in rows
                if getattr(row, "is_pending", False)
            ]
            coverage[endpoint] = (
                transfer_start,
                min([end_ms, *unsettled_times]),
            )

        settled_cashflows = [source for source in cashflows if source.is_settled]
        unresolved_trade_endpoints = {
            f"binance_spot:trades:{trade.symbol}"
            for trade in trades
            if not _spot_trade_valuation_complete(trade)
        }
        committable_coverage = {
            endpoint: bounds for endpoint, bounds in coverage.items()
            if endpoint not in unresolved_trade_endpoints
        }
        source_ids = self.repository.persist_spot_batch(
            pool_id=pool_id, epoch_id=epoch_id, trades=trades,
            cashflows=settled_cashflows, journal_events=(),
            coverage=committable_coverage,
        )
        opening_assets = dict(epoch.spot_opening_assets)
        opening_costs = dict(epoch.spot_opening_costs)
        projection = SpotProjection(
            opening_assets=opening_assets, opening_costs=opening_costs,
            unknown_basis_assets=epoch.spot_unknown_basis_assets,
        )
        sources = tuple(self.repository.load_spot_sources(epoch_id))
        before = tuple(self.repository.load_journal_events(epoch_id))
        journal_keys_by_source = {}
        for event in before:
            if event.event_type != "CORRECTION" and event.source_identity:
                journal_keys_by_source.setdefault(
                    event.source_identity, set()
                ).add(event.idempotency_key)
        effective_keys = effective_original_event_keys(before)
        durable_trades = []
        durable_cashflows = []
        missing_journal_keys = {}
        opening_evidence_incomplete = False
        for source in sorted(sources, key=spot_source_sort_key):
            expected_keys = set(spot_source_expected_journal_keys(source))
            allowed_keys = set(expected_keys)
            if (
                self.strategy_accounting_mode != "off"
                and hasattr(source, "is_buyer")
                and not source.is_buyer
            ):
                allowed_keys.add(
                    f"venue:{source.venue_identity}:strategy_realized"
                )
            persisted_keys = journal_keys_by_source.get(
                source.venue_identity, set()
            )
            unexpected_keys = persisted_keys - allowed_keys
            if unexpected_keys:
                raise RuntimeError(
                    "persisted Spot source has unexpected journal children"
                )
            compensated_source_keys = (persisted_keys & expected_keys) - effective_keys
            if compensated_source_keys and compensated_source_keys != expected_keys:
                raise RuntimeError("partial Spot source compensation is invalid")
            if compensated_source_keys == expected_keys:
                continue
            missing_journal_keys[source.venue_identity] = (
                expected_keys - persisted_keys
            )
            if hasattr(source, "is_buyer"):
                durable_trades.append(source)
                try:
                    projection.apply_trade(source)
                except ValueError as exc:
                    if _requires_spot_opening_evidence(exc):
                        opening_evidence_incomplete = True
                        break
                    raise
            elif source.is_settled:
                durable_cashflows.append(source)
                projection.apply_cashflow(source, pool_kind="SPOT")
        if opening_evidence_incomplete:
            self.repository.mark_pool_state(
                pool_id, "RECONSTRUCTING",
                "immutable baseline evidence incomplete",
            )
            return "leader"
        journal_events = [
            event
            for trade in durable_trades
            for event in spot_trade_journal_events(
                trade,
                fee_disposal_pnl=(
                    projection.native_fee_disposal_by_identity.get(
                        trade.venue_identity
                    )
                    if trade.commission
                    and trade.commission_asset
                    not in {trade.base_asset, trade.quote_asset}
                    else None
                ),
                quote_disposal_pnl=(
                    projection.quote_disposal_by_identity.get(
                        trade.venue_identity
                    )
                    if trade.is_buyer and trade.quote_asset != "USDT"
                    else None
                ),
            )
            if event.idempotency_key
            in missing_journal_keys[trade.venue_identity]
        ]
        journal_events.extend(
            cashflow_journal_event(source, pool_kind="SPOT")
            for source in durable_cashflows
            if f"venue:{source.venue_identity}"
            in missing_journal_keys[source.venue_identity]
        )
        incremental = rebuild_projection(before)
        source_by_identity = {
            source.venue_identity: source
            for source in (*durable_trades, *durable_cashflows)
        }
        for event in journal_events:
            incremental.apply(event)
            source_id = None
            source = source_by_identity.get(event.source_identity)
            exact_source_leg = source is not None and (
                not hasattr(source, "is_buyer")
                or event.idempotency_key.endswith(":base")
            )
            if exact_source_leg:
                source_id = getattr(source, "source_event_id", None)
                if source_id is None:
                    source_id = source_ids.get(source.venue_identity)
            self.repository.append_journal_event(
                epoch_id=epoch_id, source_event_id=source_id, event=event
            )
        unresolved_strategy_activity: tuple[str, ...] = ()
        if self.strategy_accounting_mode != "off":
            unresolved_strategy_activity = _append_exact_spot_attributions(
                repository=self.repository, epoch_id=epoch_id,
                trades=durable_trades, incremental=incremental,
            )
        persisted_journal = tuple(self.repository.load_journal_events(epoch_id))
        rebuilt = rebuild_projection(persisted_journal)
        projection_verified = incremental.canonical_bytes() == rebuilt.canonical_bytes()
        if not projection_verified:
            raise RuntimeError("incremental and rebuilt Spot journals differ")
        strategy_attribution_status = (
            attribution_readiness(persisted_journal)
            if self.strategy_accounting_mode != "off"
            else None
        )
        if baseline_usdt is None:
            self.repository.mark_pool_state(
                pool_id, "RECONSTRUCTING",
                "immutable baseline evidence incomplete",
            )
            return "leader"

        observed_assets = {
            balance.asset: balance.free + balance.locked
            for balance in observation.inventory
        }
        result = reconcile_spot(
            opening_usdt=baseline_usdt, opening_assets=opening_assets,
            projection=projection,
            observed_usdt=observation.total_usdt_cash,
            observed_assets=observed_assets,
        )
        required_trade_endpoints = {
            f"binance_spot:trades:{symbol}" for symbol in markets_by_symbol
        }
        covered_trade_endpoints = set(watermarks) | set(coverage)
        universe_coverage_complete = required_trade_endpoints <= covered_trade_endpoints
        valuation_evidence_incomplete = bool(projection.unresolved_identities)
        blocked = (
            result.blocked or not universe_coverage_complete
            or valuation_evidence_incomplete or cashflow_evidence_incomplete
        )
        authorization_blocked = blocked or bool(epoch.spot_unknown_basis_assets)
        status = "BROKEN" if blocked else result.status
        signed_readback_at = datetime.fromtimestamp(
            observation.fetched_at_ms / 1000, tz=timezone.utc
        )
        reconciliation_id = self.repository.record_spot_reconciliation(
            epoch_id=epoch_id, currency="USDT", asset="USDT",
            source_snapshot_id=snapshot_id, expected_amount=result.expected_usdt,
            observed_amount=result.observed_usdt,
            source_fresh_at=signed_readback_at,
            evidence_watermark=rebuilt.content_hash, status=status,
            entry_authorization_enabled=(
                self.ledger_mode == "active" and not authorization_blocked
                and epoch.state == "ACTIVE"
            ), projection_verified=projection_verified,
        )
        self.repository.sweep_expired_symbol_risk_configuration_leases(
            pool_key=self.pool_key,
        )
        self.repository.reconcile_symbol_risk_configuration_leases(
            pool_id=pool_id, epoch_id=epoch_id,
            signed_readback_at=signed_readback_at,
        )
        self.repository.reconcile_capital_reservations(
            pool_id=pool_id, epoch_id=epoch_id,
        )
        calendar_timezone = epoch.risk_timezone
        persisted_timezone = calendar_timezone
        if persisted_timezone and persisted_timezone != self.risk_timezone:
            log.warning(
                "Configured RISK_TIMEZONE=%s differs from persisted %s; "
                "the immutable epoch calendar remains %s",
                self.risk_timezone, persisted_timezone, calendar_timezone,
            )
        window = risk_day_for_instant(
            datetime.fromtimestamp(
                observation.fetched_at_ms / 1000, tz=timezone.utc
            ),
            calendar_timezone,
        )
        if hasattr(self.repository, "record_daily_baseline"):
            self.repository.record_daily_baseline(
                epoch_id=epoch_id, risk_date=window.risk_date,
                risk_timezone=calendar_timezone, currency="USDT", asset="USDT",
                amount=journal_baseline_amount(
                    baseline_usdt, persisted_journal, window,
                ),
                reconciliation_run_id=reconciliation_id,
            )
        self.repository.mark_pool_state(
            pool_id, "INELIGIBLE" if authorization_blocked else "ELIGIBLE",
            (
                "Spot opening cost basis unknown"
                if epoch.spot_unknown_basis_assets
                else None if not blocked
                else "Spot valuation evidence incomplete"
                if valuation_evidence_incomplete
                else "Spot universe coverage incomplete"
                if not universe_coverage_complete
                else "Spot cash-flow evidence unavailable in Binance demo"
                if cashflow_evidence_incomplete
                else "Spot reconciliation difference"
            ),
        )
        self.repository.advance_spot_watermarks(
            pool_id=pool_id, epoch_id=epoch_id,
            coverage=committable_coverage,
        )
        self.repository.publish_component_state(
            state="RUNNING", pool_id=pool_id, epoch_id=epoch_id,
            leader=True, last_account_read_ms=observation.fetched_at_ms,
            strategy_display_eligible=(
                not unresolved_strategy_activity
                and strategy_attribution_status.authoritative_display_eligible
                if strategy_attribution_status is not None else None
            ),
            strategy_display_block_reason=(
                "unresolved external/manual Spot strategy activity"
                if unresolved_strategy_activity
                else (
                    strategy_attribution_status.block_reason
                    if strategy_attribution_status is not None else None
                )
            ),
        )
        return "leader"


class ReconnectingCoordinatorRuntime:
    """Own one DB session/coordinator generation and replace it after failover."""

    def __init__(
        self,
        *,
        connection_factory,
        revision: str,
        account_namespace: str,
        pool_key: str,
        repository_factory=AccountingRepository,
        coordinator_factory=ObservationCoordinator,
        health_writer=None,
        ledger_mode: str | None = None,
        pool_kind: str = "FUTURES",
        spot_markets: tuple[tuple[str, str, str], ...] = (),
        risk_timezone: str = "UTC",
        strategy_accounting_mode: str = "off",
        allow_unavailable_demo_cashflows: bool = False,
    ):
        self.connection_factory = connection_factory
        self.repository_factory = repository_factory
        self.coordinator_factory = coordinator_factory
        self.revision = revision
        self.account_namespace = account_namespace
        self.pool_key = pool_key
        self.health_writer = health_writer or _write_health
        self.ledger_mode = ledger_mode
        self.pool_kind = pool_kind
        self.spot_markets = spot_markets
        self.risk_timezone = validate_iana_timezone(risk_timezone)
        if strategy_accounting_mode not in {"off", "shadow", "display"}:
            raise ValueError("invalid strategy accounting mode")
        self.strategy_accounting_mode = strategy_accounting_mode
        self.allow_unavailable_demo_cashflows = allow_unavailable_demo_cashflows
        self.connection = None
        self.repository = None
        self.coordinator = None
        self._retry_after_seconds = 0.0

    def _connect(self) -> None:
        connection = self.connection_factory()
        self.connection = connection
        try:
            repository_kwargs = {"revision": self.revision}
            self.repository = self.repository_factory(connection, **repository_kwargs)
            coordinator_kwargs = dict(
                repository=self.repository,
                account_namespace=self.account_namespace,
                pool_key=self.pool_key,
                risk_timezone=self.risk_timezone,
                strategy_accounting_mode=self.strategy_accounting_mode,
            )
            if self.ledger_mode is not None:
                if self.pool_kind == "SPOT":
                    coordinator_kwargs.update(
                        ledger_mode=self.ledger_mode,
                        markets=self.spot_markets,
                        allow_unavailable_demo_cashflows=(
                            self.allow_unavailable_demo_cashflows
                        ),
                    )
                else:
                    coordinator_kwargs.update(
                        ledger_mode=self.ledger_mode, pool_kind=self.pool_kind
                    )
            self.coordinator = self.coordinator_factory(**coordinator_kwargs)
        except Exception:
            self._discard()
            raise

    def _discard(self) -> None:
        repository = self.repository
        connection = self.connection
        self.coordinator = None
        self.repository = None
        self.connection = None
        if repository is not None:
            try:
                repository.release_leader()
            except Exception:
                pass
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass

    def _rollback(self) -> None:
        if self.connection is None:
            return
        try:
            self.connection.rollback()
        except Exception:
            pass

    def run_cycle(self) -> str:
        try:
            if self.coordinator is None:
                self._connect()
            state = self.coordinator.run_once()
        except BinanceRateLimitError as exc:
            log.warning(
                "Binance rate limit; deferring accounting cycle for %.3fs",
                exc.retry_after_seconds,
            )
            self._rollback()
            self._retry_after_seconds = max(
                self._retry_after_seconds, exc.retry_after_seconds,
            )
            state = "stale"
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            log.exception(
                "accounting database session lost; discarding writer generation"
            )
            self._discard()
            state = "stale"
        except Exception:
            log.exception("accounting observation cycle failed")
            self._rollback()
            state = "stale"
        self.health_writer(state)
        return state

    def consume_retry_after_seconds(self) -> float:
        delay = self._retry_after_seconds
        self._retry_after_seconds = 0.0
        return delay

    def close(self) -> None:
        self._discard()


def _revision() -> str:
    return (os.environ.get("NTV3_BUILD_REVISION") or "unknown").strip()


def _parse_spot_markets(value: str) -> tuple[tuple[str, str, str], ...]:
    markets = []
    for item in filter(None, (part.strip() for part in value.split(","))):
        fields = tuple(part.strip().upper() for part in item.split(":"))
        if len(fields) != 3 or any(not field.isalnum() for field in fields):
            raise RuntimeError("ACCOUNTING_SPOT_MARKETS must be SYMBOL:BASE:QUOTE")
        markets.append(fields)
    return tuple(markets)


def _demo_cashflow_exception_enabled() -> bool:
    value = os.environ.get(
        "ACCOUNTING_DEMO_ALLOW_UNAVAILABLE_CASHFLOWS", "false",
    ).strip().lower()
    if value not in {"true", "false"}:
        raise RuntimeError(
            "ACCOUNTING_DEMO_ALLOW_UNAVAILABLE_CASHFLOWS must be true or false"
        )
    if value == "false":
        return False
    environment = accounting_binance_environment_identity(
        resolve_accounting_binance_runtime()
    )
    if environment != "demo":
        raise RuntimeError(
            "ACCOUNTING_DEMO_ALLOW_UNAVAILABLE_CASHFLOWS requires exact Binance demo"
        )
    return True


def _write_health(state: str) -> None:
    HEALTH_PATH.write_text(f"{int(time.time())} {state}\n")


def healthcheck() -> int:
    try:
        timestamp_text, state = HEALTH_PATH.read_text().split()[:2]
        timestamp = int(timestamp_text)
    except (OSError, ValueError, IndexError):
        return 1
    return 0 if time.time() - timestamp < 30 and state != "stale" else 1


def _sleep_to_poll_deadline(
    started_at: float,
    *,
    monotonic=time.monotonic,
    sleep=time.sleep,
    minimum_delay_seconds: float = 0.0,
) -> None:
    elapsed = monotonic() - started_at
    sleep(max(
        0.0, POLL_INTERVAL_SECONDS - elapsed,
        float(minimum_delay_seconds),
    ))


def run() -> None:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    if settings.accounting_mode == "off":
        log.info("ACCOUNTING_MODE=off; signed observation is disabled")
        while True:
            cycle_started = time.monotonic()
            _write_health("off")
            _sleep_to_poll_deadline(cycle_started)

    namespace = (os.environ.get("ACCOUNTING_ACCOUNT_NAMESPACE") or "").strip()
    if not namespace:
        raise RuntimeError("ACCOUNTING_ACCOUNT_NAMESPACE is required when accounting is enabled")
    pool_key = (os.environ.get("ACCOUNTING_POOL_KEY") or "binance-futures-usdt").strip()
    pool_kind = settings.accounting_pool_kind.upper()
    spot_markets = _parse_spot_markets(settings.accounting_spot_markets)
    if pool_kind == "SPOT" and not spot_markets:
        raise RuntimeError("ACCOUNTING_SPOT_MARKETS is required for a Spot pool")
    runtime = ReconnectingCoordinatorRuntime(
        connection_factory=lambda: psycopg2.connect(
            resolve_dsn("accounting"), connect_timeout=5
        ),
        revision=_revision(),
        account_namespace=namespace,
        pool_key=pool_key,
        coordinator_factory=(
            SpotObservationCoordinator if pool_kind == "SPOT"
            else ObservationCoordinator
        ),
        ledger_mode=settings.accounting_ledger_mode,
        pool_kind=pool_kind,
        spot_markets=spot_markets,
        risk_timezone=settings.risk_timezone,
        strategy_accounting_mode=settings.strategy_accounting_mode,
        allow_unavailable_demo_cashflows=_demo_cashflow_exception_enabled(),
    )
    try:
        while True:
            cycle_started = time.monotonic()
            runtime.run_cycle()
            _sleep_to_poll_deadline(
                cycle_started,
                minimum_delay_seconds=runtime.consume_retry_after_seconds(),
            )
    finally:
        runtime.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--healthcheck", action="store_true")
    args = parser.parse_args()
    raise SystemExit(healthcheck()) if args.healthcheck else run()
