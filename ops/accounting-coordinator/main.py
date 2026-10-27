"""Single-writer, read-only Binance accounting observation coordinator."""
from __future__ import annotations

import argparse
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg2

from nui.sdk.dsn import resolve_dsn
from nui.sdk.settings import get_settings
from nui.sdk.venue_binance import (
    fetch_futures_account_observation,
    fetch_futures_income_events,
)
from repository import ActiveEpoch, AccountingRepository


log = logging.getLogger("accounting_coordinator")
POLL_INTERVAL_SECONDS = 5.0
DEFAULT_INCOME_OVERLAP_MS = 5 * 60 * 1000
DEFAULT_STALE_AFTER_MS = 30 * 1000
HEALTH_PATH = Path("/tmp/accounting_coordinator_health")


class ObservationCoordinator:
    def __init__(
        self,
        *,
        repository,
        account_namespace: str,
        pool_key: str,
        fetch_account=fetch_futures_account_observation,
        fetch_income=fetch_futures_income_events,
        clock_ms=lambda: int(time.time() * 1000),
        income_overlap_ms: int = DEFAULT_INCOME_OVERLAP_MS,
        stale_after_ms: int = DEFAULT_STALE_AFTER_MS,
    ):
        self.repository = repository
        self.account_namespace = account_namespace
        self.pool_key = pool_key
        self.fetch_account = fetch_account
        self.fetch_income = fetch_income
        self.clock_ms = clock_ms
        self.income_overlap_ms = income_overlap_ms
        self.stale_after_ms = stale_after_ms
        self._leader = False

    def _publish(self, state, pool_id=None, epoch_id=None, reason=None, **evidence):
        self.repository.publish_component_state(
            state=state, pool_id=pool_id, epoch_id=epoch_id, reason=reason,
            **evidence,
        )

    def _degraded(self, pool_id, pool_state, reason, epoch_id=None):
        self.repository.mark_pool_state(pool_id, pool_state, reason)
        self._publish(
            "DEGRADED", pool_id=pool_id, epoch_id=epoch_id, reason=reason
        )
        return "stale"

    def run_once(self) -> str:
        if not self._leader:
            self._leader = self.repository.try_acquire_leader(self.pool_key)
        if not self._leader:
            return "follower"

        observation = self.fetch_account()
        if observation is None:
            pool_id = (
                self.repository.pool_id(self.pool_key)
                if hasattr(self.repository, "pool_id") else None
            )
            return self._degraded(
                pool_id, "STALE", "account observation unavailable"
            )

        pool_id = self.repository.ensure_pool(
            pool_key=self.pool_key,
            account_namespace=self.account_namespace,
            observation=observation,
        )
        epoch = self.repository.active_epoch(pool_id)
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
        if self.clock_ms() - observation.fetched_at_ms > self.stale_after_ms:
            self.repository.persist_account_snapshot(
                pool_id, epoch_id, observation, freshness_state="STALE"
            )
            return self._degraded(
                pool_id, "STALE", "account observation stale", epoch_id
            )

        epoch = self.repository.ensure_approved_epoch(pool_id)
        epoch_id = epoch.id

        cutoff = epoch.cutoff_at if isinstance(epoch, ActiveEpoch) else None

        self.repository.persist_account_snapshot(
            pool_id, epoch_id, observation, freshness_state="FRESH"
        )

        watermark = self.repository.income_watermark(pool_id)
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
        self.repository.mark_pool_state(
            pool_id, "RECONSTRUCTING", "approved reconstruction incomplete"
        )
        self._publish(
            "RUNNING",
            pool_id=pool_id,
            epoch_id=epoch_id,
            leader=True,
            last_account_read_ms=observation.fetched_at_ms,
            income_watermark_ms=end_ms,
            lag_ms=max(0, end_ms - observation.fetched_at_ms),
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
    ):
        self.connection_factory = connection_factory
        self.repository_factory = repository_factory
        self.coordinator_factory = coordinator_factory
        self.revision = revision
        self.account_namespace = account_namespace
        self.pool_key = pool_key
        self.health_writer = health_writer or _write_health
        self.connection = None
        self.repository = None
        self.coordinator = None

    def _connect(self) -> None:
        connection = self.connection_factory()
        self.connection = connection
        try:
            self.repository = self.repository_factory(
                connection, revision=self.revision
            )
            self.coordinator = self.coordinator_factory(
                repository=self.repository,
                account_namespace=self.account_namespace,
                pool_key=self.pool_key,
            )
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

    def close(self) -> None:
        self._discard()


def _revision() -> str:
    return (os.environ.get("NTV3_BUILD_REVISION") or "unknown").strip()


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
) -> None:
    elapsed = monotonic() - started_at
    sleep(max(0.0, POLL_INTERVAL_SECONDS - elapsed))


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
    runtime = ReconnectingCoordinatorRuntime(
        connection_factory=lambda: psycopg2.connect(
            resolve_dsn("accounting"), connect_timeout=5
        ),
        revision=_revision(),
        account_namespace=namespace,
        pool_key=pool_key,
    )
    try:
        while True:
            cycle_started = time.monotonic()
            runtime.run_cycle()
            _sleep_to_poll_deadline(cycle_started)
    finally:
        runtime.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--healthcheck", action="store_true")
    args = parser.parse_args()
    raise SystemExit(healthcheck()) if args.healthcheck else run()
