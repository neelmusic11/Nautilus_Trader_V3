"""PostgreSQL persistence for the Phase-1 accounting observation service."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Iterable

from nui.sdk.accounting_types import FuturesAccountObservation, FuturesIncomeEvent


INCOME_SOURCE = "binance_fapi_v1_income"
APPROVED_RECONSTRUCTION_CUTOFF = datetime(
    2026, 10, 22, 19, 11, 53, tzinfo=timezone.utc
)
APPROVED_RECONSTRUCTION_METHOD = "VENUE_INCOME_REPLAY"


def stable_advisory_lock_key(pool_key: str) -> int:
    """Derive a process/version-independent signed int64 advisory-lock key."""
    if not isinstance(pool_key, str) or not pool_key:
        raise ValueError("pool_key must be a non-empty string")
    digest = hashlib.blake2b(
        f"nt-v3:accounting-coordinator:v1:{pool_key}".encode(), digest_size=8
    ).digest()
    return int.from_bytes(digest, byteorder="big", signed=True)


def _utc_from_ms(value: int) -> datetime:
    return datetime.fromtimestamp(value / 1000, tz=timezone.utc)


def _json_payload(value) -> str:
    return json.dumps(asdict(value), default=str, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class ActiveEpoch:
    id: str
    cutoff_at: datetime
    state: str = "ACTIVE"


class AccountingRepository:
    """Narrow single-connection repository owned by the elected writer."""

    def __init__(self, connection, *, revision: str):
        if not revision:
            raise ValueError("coordinator revision is required")
        self.connection = connection
        self.revision = revision
        self._lock_key: int | None = None

    def try_acquire_leader(self, pool_key: str) -> bool:
        key = stable_advisory_lock_key(pool_key)
        with self.connection.cursor() as cur:
            cur.execute("SELECT pg_catalog.pg_try_advisory_lock(%s)", (key,))
            row = cur.fetchone()
        acquired = bool(row and row[0])
        if acquired:
            self._lock_key = key
        return acquired

    def release_leader(self) -> None:
        if self._lock_key is None:
            return
        with self.connection.cursor() as cur:
            cur.execute(
                "SELECT pg_catalog.pg_advisory_unlock(%s)", (self._lock_key,)
            )
        self._lock_key = None

    def pool_id(self, pool_key: str) -> str | None:
        with self.connection.cursor() as cur:
            cur.execute(
                "SELECT id::text FROM public.accounting_pools WHERE pool_key=%s",
                (pool_key,),
            )
            row = cur.fetchone()
        return str(row[0]) if row else None

    def ensure_pool(
        self,
        *,
        pool_key: str,
        account_namespace: str,
        observation: FuturesAccountObservation,
    ) -> str:
        fingerprint = hashlib.sha256(account_namespace.encode()).hexdigest()
        eligibility = "RECONSTRUCTING"
        reason = "observation cycle pending"
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.accounting_pools
                        (pool_key, venue, account_fingerprint, pool_kind, asset,
                         account_mode, position_mode, eligibility_state,
                         ineligibility_reason)
                    VALUES (%s, 'BINANCE', %s, 'FUTURES', 'USDT', %s, %s, %s, %s)
                    ON CONFLICT (pool_key) DO NOTHING
                    RETURNING id::text
                    """,
                    (
                        pool_key,
                        fingerprint,
                        observation.account_mode.upper(),
                        observation.position_mode.upper(),
                        eligibility,
                        reason,
                    ),
                )
                row = cur.fetchone()
                if row:
                    return str(row[0])
                cur.execute(
                    """
                    SELECT id::text, venue, account_fingerprint, pool_kind, asset
                      FROM public.accounting_pools WHERE pool_key=%s
                    """,
                    (pool_key,),
                )
                row = cur.fetchone()
                expected = ("BINANCE", fingerprint, "FUTURES", "USDT")
                if not row or tuple(row[1:]) != expected:
                    raise RuntimeError("existing accounting pool identity does not match")
                pool_id = str(row[0])
                cur.execute(
                    """
                    UPDATE public.accounting_pools
                       SET account_mode=%s, position_mode=%s,
                           eligibility_state=%s, ineligibility_reason=%s,
                           updated_at=clock_timestamp()
                     WHERE id=%s
                    """,
                    (
                        observation.account_mode.upper(),
                        observation.position_mode.upper(),
                        eligibility,
                        reason,
                        pool_id,
                    ),
                )
                return pool_id

    def active_epoch(self, pool_id: str) -> ActiveEpoch | None:
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT id::text, cutoff_at, state
                  FROM public.accounting_epochs
                 WHERE pool_id=%s AND state <> 'CLOSED'
                """,
                (pool_id,),
            )
            row = cur.fetchone()
        return (
            ActiveEpoch(id=str(row[0]), cutoff_at=row[1], state=str(row[2]))
            if row else None
        )

    def ensure_approved_epoch(self, pool_id: str) -> ActiveEpoch:
        """Create or resume the one approved Phase-1 reconstruction epoch."""
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT id::text, cutoff_at, state
                      FROM public.ensure_approved_accounting_epoch(%s)
                    """,
                    (pool_id,),
                )
                row = cur.fetchone()
                if row is None:
                    raise RuntimeError("approved accounting epoch bootstrap returned no row")
                return ActiveEpoch(
                    id=str(row[0]), cutoff_at=row[1], state=str(row[2])
                )

    def income_watermark(self, pool_id: str) -> datetime | None:
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT cursor_event_time
                  FROM public.accounting_ingestion_watermarks
                 WHERE pool_id=%s AND source_endpoint=%s
                """,
                (pool_id, INCOME_SOURCE),
            )
            row = cur.fetchone()
        return row[0] if row else None

    def persist_account_snapshot(
        self,
        pool_id: str,
        epoch_id: str | None,
        observation: FuturesAccountObservation,
        *,
        freshness_state: str,
    ) -> None:
        if freshness_state not in {
            "FRESH", "STALE", "MISSING", "INVALID_MODE", "RECONSTRUCTING",
        }:
            raise ValueError("invalid account snapshot freshness state")
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.venue_account_snapshots
                        (pool_id, epoch_id, source_endpoint, source_event_time,
                         fetched_at, coordinator_revision, raw_payload_hash,
                         account_mode, position_mode, freshness_state, asset,
                         wallet_balance, total_margin_balance,
                         total_unrealized_profit, available_balance, raw_payload)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s::jsonb)
                    """,
                    (
                        pool_id,
                        epoch_id,
                        observation.source,
                        _utc_from_ms(observation.source_event_time_ms),
                        _utc_from_ms(observation.fetched_at_ms),
                        self.revision,
                        observation.raw_payload_hash,
                        observation.account_mode.upper(),
                        observation.position_mode.upper(),
                        freshness_state,
                        observation.asset,
                        observation.wallet_balance,
                        observation.total_margin_balance,
                        observation.total_unrealized_profit,
                        observation.available_balance,
                        _json_payload(observation),
                    ),
                )

    def persist_income_batch(
        self,
        *,
        pool_id: str,
        epoch_id: str,
        events: Iterable[FuturesIncomeEvent],
        overlap_boundary: datetime,
        covered_through: datetime,
    ) -> None:
        unique: dict[str, FuturesIncomeEvent] = {}
        for event in events:
            prior = unique.get(event.venue_identity)
            if prior and prior.raw_payload_hash != event.raw_payload_hash:
                raise RuntimeError("conflicting income payload for stable venue identity")
            unique[event.venue_identity] = event
        ordered = sorted(
            unique.values(), key=lambda item: (item.event_time_ms, item.venue_identity)
        )
        cursor_event = covered_through
        cursor_identity = ordered[-1].venue_identity if ordered else None
        last_fetch = (
            _utc_from_ms(max(item.fetched_at_ms for item in ordered))
            if ordered else datetime.now(timezone.utc)
        )
        with self.connection:
            with self.connection.cursor() as cur:
                for event in ordered:
                    cur.execute(
                        """
                        INSERT INTO public.venue_account_events
                            (pool_id, epoch_id, source_endpoint, event_type, asset,
                             symbol, venue_transaction_id, venue_identity,
                             event_time, amount, fetched_at, raw_payload_hash,
                             raw_payload)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                                %s, %s, %s::jsonb)
                        ON CONFLICT (pool_id, source_endpoint, venue_identity)
                        DO NOTHING
                        RETURNING raw_payload_hash
                        """,
                        (
                            pool_id,
                            epoch_id,
                            event.source,
                            event.income_type,
                            event.asset,
                            event.symbol,
                            event.venue_transaction_id,
                            event.venue_identity,
                            _utc_from_ms(event.event_time_ms),
                            event.amount,
                            _utc_from_ms(event.fetched_at_ms),
                            event.raw_payload_hash,
                            _json_payload(event),
                        ),
                    )
                    inserted = cur.fetchone()
                    if inserted is None:
                        cur.execute(
                            """
                            SELECT raw_payload_hash
                              FROM public.venue_account_events
                             WHERE pool_id=%s AND source_endpoint=%s
                               AND venue_identity=%s
                            """,
                            (pool_id, event.source, event.venue_identity),
                        )
                        existing = cur.fetchone()
                        if not existing or existing[0] != event.raw_payload_hash:
                            raise RuntimeError(
                                "conflicting persisted income payload for stable venue identity"
                            )
                cur.execute(
                    """
                    INSERT INTO public.accounting_ingestion_watermarks
                        (pool_id, source_endpoint, cursor_event_time,
                         cursor_venue_identity, overlap_boundary,
                         last_successful_fetch, coordinator_revision)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (pool_id, source_endpoint) DO UPDATE SET
                        cursor_event_time=GREATEST(
                            EXCLUDED.cursor_event_time,
                            accounting_ingestion_watermarks.cursor_event_time),
                        cursor_venue_identity=COALESCE((
                            SELECT event.venue_identity
                              FROM public.venue_account_events AS event
                             WHERE event.pool_id=EXCLUDED.pool_id
                               AND event.source_endpoint=EXCLUDED.source_endpoint
                             ORDER BY event.event_time DESC,
                                      event.venue_identity DESC
                             LIMIT 1
                        ), accounting_ingestion_watermarks.cursor_venue_identity),
                        overlap_boundary=GREATEST(
                            EXCLUDED.overlap_boundary,
                            accounting_ingestion_watermarks.overlap_boundary),
                        last_successful_fetch=GREATEST(
                            EXCLUDED.last_successful_fetch,
                            accounting_ingestion_watermarks.last_successful_fetch),
                        coordinator_revision=EXCLUDED.coordinator_revision,
                        updated_at=clock_timestamp()
                    """,
                    (
                        pool_id,
                        INCOME_SOURCE,
                        cursor_event,
                        cursor_identity,
                        overlap_boundary,
                        last_fetch,
                        self.revision,
                    ),
                )

    def mark_pool_state(
        self, pool_id: str | None, state: str, reason: str | None = None
    ) -> None:
        if pool_id is None:
            return
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    UPDATE public.accounting_pools
                       SET eligibility_state=%s, ineligibility_reason=%s,
                           updated_at=clock_timestamp()
                     WHERE id=%s
                    """,
                    (state, reason, pool_id),
                )

    def publish_component_state(
        self,
        *,
        state: str,
        pool_id: str | None,
        epoch_id: str | None,
        reason: str | None = None,
        leader: bool = True,
        last_account_read_ms: int | None = None,
        income_watermark_ms: int | None = None,
        lag_ms: int | None = None,
    ) -> None:
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
        payload = {
            "type": "COMPONENT_STATE",
            "event": "COMPONENT_STATE",
            "component_id": "accounting-coordinator",
            "component_type": "ACCOUNTING_COORDINATOR",
            "trader_id": "nt-v3",
            "state": state,
            "pool_id": pool_id,
            "epoch_id": epoch_id,
            "reason": reason,
            "leader": leader,
            "last_successful_account_read_ms": last_account_read_ms,
            "income_watermark_ms": income_watermark_ms,
            "lag_ms": lag_ms,
            "coordinator_revision": self.revision,
            "ts_event": now_ms * 1_000_000,
            "ts_init": now_ms * 1_000_000,
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.events (category, type, severity, payload)
                    VALUES (%s, %s, %s, %s::jsonb)
                    """,
                    (
                        "component_state",
                        state,
                        "ERROR" if state in {"FAULTED", "DEGRADED"} else "INFO",
                        encoded,
                    ),
                )
                cur.execute(
                    "SELECT pg_catalog.pg_notify(%s, %s)",
                    ("nautilus_events", encoded),
                )
