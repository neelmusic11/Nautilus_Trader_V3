"""PostgreSQL persistence for the Phase-1 accounting observation service."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal
from typing import Iterable, Mapping

from nui.sdk.accounting_types import (
    BinanceCashflowEvent as CashflowEvent,
    FuturesAccountObservation, FuturesFundingRateEvent, FuturesIncomeEvent,
    SpotAccountObservation, SpotTradeEvent,
)
from nui.sdk.risk_calendar import validate_iana_timezone
from nui.sdk.venue_binance import (
    accounting_account_fingerprint,
    accounting_account_fingerprint_v1,
)


INCOME_SOURCE = "binance_fapi_v1_income"
FUNDING_RATE_SOURCE = "binance_fapi_v1_funding_rate"
APPROVED_RECONSTRUCTION_CUTOFF = datetime(
    2026, 10, 22, 19, 11, 53, tzinfo=timezone.utc
)
APPROVED_RECONSTRUCTION_METHOD = "VENUE_INCOME_REPLAY"


def _binance_futures_symbol(instrument_id: str) -> str:
    """Return the exact Binance ticker encoded by one NT futures instrument."""
    value = str(instrument_id or "").strip().upper()
    if not value.endswith(".BINANCE"):
        return ""
    value = value[:-len(".BINANCE")]
    if value.endswith("-PERP"):
        value = value[:-len("-PERP")]
    return value if value and "." not in value and "-" not in value else ""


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


_SPOT_VALUATION_FIELDS = (
    "quote_usdt_value", "quote_valuation_time_ms", "quote_valuation_hash",
    "quote_valuation_payload", "commission_quote_value",
    "commission_valuation_time_ms", "commission_valuation_hash",
    "commission_valuation_payload",
)


def _spot_trade_raw_payload(trade: SpotTradeEvent) -> str:
    """Serialize only immutable signed-trade evidence, never public enrichment."""
    value = asdict(trade)
    for field_name in _SPOT_VALUATION_FIELDS:
        value.pop(field_name, None)
    return json.dumps(value, default=str, sort_keys=True, separators=(",", ":"))


def _spot_valuation_rows(trade: SpotTradeEvent) -> tuple[dict, ...]:
    rows = []
    for kind, asset, native_amount, value, event_time, evidence_hash, payload in (
        (
            "QUOTE_USDT", trade.quote_asset, trade.quote_quantity,
            trade.quote_usdt_value, trade.quote_valuation_time_ms,
            trade.quote_valuation_hash, trade.quote_valuation_payload,
        ),
        (
            "COMMISSION_USDT", trade.commission_asset, trade.commission,
            trade.commission_quote_value, trade.commission_valuation_time_ms,
            trade.commission_valuation_hash, trade.commission_valuation_payload,
        ),
    ):
        if value is None:
            continue
        if event_time != trade.event_time_ms or not evidence_hash or payload is None:
            raise RuntimeError("incomplete Spot valuation provenance")
        actual_hash = hashlib.sha256(json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ).encode()).hexdigest()
        if actual_hash != evidence_hash:
            raise RuntimeError("Spot valuation payload hash differs from evidence")
        rows.append({
            "source": "binance_api_v3_agg_trades",
            "event_type": "SPOT_VALUATION",
            "valuation_kind": kind,
            "venue_identity": f"{trade.venue_identity}:valuation:{kind.lower()}",
            "parent_identity": trade.venue_identity,
            "asset": asset,
            "native_amount": native_amount,
            "usdt_value": value,
            "event_time_ms": event_time,
            "fetched_at_ms": trade.fetched_at_ms,
            "raw_payload_hash": evidence_hash,
            "raw_payload": tuple(payload),
            "symbol": trade.symbol,
            "trade_id": trade.trade_id,
        })
    return tuple(rows)


@dataclass(frozen=True)
class ActiveEpoch:
    id: str
    cutoff_at: datetime
    state: str = "ACTIVE"
    baseline_wallet: Decimal | None = None
    risk_timezone: str = "UTC"
    spot_opening_assets: tuple[tuple[str, Decimal], ...] = ()
    spot_opening_costs: tuple[tuple[str, Decimal], ...] = ()
    spot_unknown_basis_assets: tuple[str, ...] = ()
    spot_symbol_registry: tuple[tuple[str, str, str], ...] = ()


@dataclass(frozen=True)
class PersistedSpotSource:
    """A durable venue source plus its immutable database identity."""

    source_event_id: int
    value: object

    def __getattr__(self, name: str):
        return getattr(self.value, name)


@dataclass(frozen=True)
class PersistedIncomeSource:
    """A durable Futures income row plus its protected source-event id."""

    source_event_id: int
    value: FuturesIncomeEvent

    def __getattr__(self, name: str):
        return getattr(self.value, name)


@dataclass(frozen=True)
class FuturesSettlementResult:
    reconciliation_run_id: str
    effective_status: str
    settlement_window_id: str | None
    first_seen_at: datetime | None
    deadline_at: datetime | None
    effective_expired: bool
    block_reason: str | None
    entry_authorization_enabled: bool
    expected_amount: Decimal
    observed_amount: Decimal
    difference: Decimal
    expected_margin: Decimal
    observed_margin: Decimal
    margin_difference: Decimal
    evidence_watermark: str


@dataclass(frozen=True)
class FuturesSettlementExpiryResult:
    reconciliation_run_id: str | None
    effective_status: str
    settlement_window_id: str | None
    deadline_at: datetime | None
    block_reason: str | None


class AccountingRepository:
    """Narrow single-connection repository owned by the elected writer."""

    def __init__(
        self, connection, *, revision: str,
        account_fingerprint: str | None = None,
    ):
        if not revision:
            raise ValueError("coordinator revision is required")
        self.connection = connection
        self.revision = revision
        self.account_fingerprint = account_fingerprint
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

    def initialize_risk_timezone(self, requested_timezone: str) -> dict:
        """Atomically initialize the protected calendar or return its winner."""
        requested = validate_iana_timezone(requested_timezone)
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    "SELECT public.initialize_accounting_risk_timezone(%s)",
                    (requested,),
                )
                row = cur.fetchone()
        result = row[0] if row else None
        if not isinstance(result, dict):
            raise RuntimeError(
                "protected risk timezone initialization returned no result"
            )
        persisted = validate_iana_timezone(result.get("risk_timezone"))
        warning = result.get("warning")
        if warning is not None and not isinstance(warning, str):
            raise RuntimeError("protected risk timezone warning is malformed")
        return {
            "risk_timezone": persisted,
            "previous_risk_timezone": result.get("previous_risk_timezone"),
            "changed": result.get("changed") is True,
            "warning": warning,
        }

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
        observation: FuturesAccountObservation | SpotAccountObservation,
        account_uid: int | None = None,
    ) -> str:
        is_spot = isinstance(observation, SpotAccountObservation)
        observed_uid = observation.account_uid if is_spot else account_uid
        if observed_uid is None:
            raise RuntimeError("signed Binance account UID is required")
        fingerprint = accounting_account_fingerprint(
            account_uid=observed_uid, account_namespace=account_namespace,
        )
        self.account_fingerprint = fingerprint
        pool_kind = "SPOT" if is_spot else "FUTURES"
        account_mode = "CASH" if is_spot else observation.account_mode.upper()
        position_mode = "CASH" if is_spot else observation.position_mode.upper()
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
                    VALUES (%s, 'BINANCE', %s, %s, 'USDT', %s, %s, %s, %s)
                    ON CONFLICT (pool_key) DO NOTHING
                    RETURNING id::text
                    """,
                    (
                        pool_key,
                        fingerprint,
                        pool_kind,
                        account_mode,
                        position_mode,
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
                expected = ("BINANCE", fingerprint, pool_kind, "USDT")
                legacy_fingerprint = hashlib.sha256(account_namespace.encode()).hexdigest()
                legacy_uid_fingerprint = accounting_account_fingerprint_v1(
                    account_uid=observed_uid,
                )
                if (
                    row and row[1] == "BINANCE"
                    and row[2] == legacy_uid_fingerprint
                    and tuple(row[3:]) == (pool_kind, "USDT")
                ):
                    cur.execute(
                        "SELECT public.rebind_unbound_accounting_pool_identity(%s,%s,%s)",
                        (pool_key, observed_uid, fingerprint),
                    )
                    rebound = cur.fetchone()
                    if not rebound or rebound[0] is not True:
                        raise RuntimeError(
                            "environment-unbound accounting pool identity requires "
                            "operator reset/migration"
                        )
                    row = (row[0], "BINANCE", fingerprint, pool_kind, "USDT")
                if (
                    row and row[1] == "BINANCE"
                    and row[2] == legacy_fingerprint
                    and tuple(row[3:]) == (pool_kind, "USDT")
                ):
                    cur.execute(
                        "SELECT public.rebind_empty_accounting_pool_identity(%s,%s,%s)",
                        (pool_key, account_namespace, fingerprint),
                    )
                    rebound = cur.fetchone()
                    if not rebound or rebound[0] is not True:
                        raise RuntimeError(
                            "legacy accounting pool identity requires operator migration"
                        )
                    row = (row[0], "BINANCE", fingerprint, pool_kind, "USDT")
                if not row or tuple(row[1:]) != expected:
                    raise RuntimeError("existing accounting pool identity does not match")
                pool_id = str(row[0])
                cur.execute(
                    """
                    UPDATE public.accounting_pools
                       SET account_mode=%s, position_mode=%s,
                           updated_at=clock_timestamp()
                     WHERE id=%s
                    """,
                    (
                        account_mode,
                        position_mode,
                        pool_id,
                    ),
                )
                return pool_id

    def active_epoch(self, pool_id: str) -> ActiveEpoch | None:
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT id::text, cutoff_at, state, baseline_wallet, risk_timezone
                  FROM public.accounting_epochs
                 WHERE pool_id=%s AND state <> 'CLOSED'
                """,
                (pool_id,),
            )
            row = cur.fetchone()
        return (
            ActiveEpoch(
                id=str(row[0]), cutoff_at=row[1], state=str(row[2]),
                baseline_wallet=Decimal(row[3]) if len(row) > 3 and row[3] is not None else None,
                risk_timezone=str(row[4]) if len(row) > 4 and row[4] else "UTC",
            )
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
                cur.execute(
                    "SELECT risk_timezone FROM public.accounting_epochs WHERE id=%s",
                    (row[0],),
                )
                timezone_row = cur.fetchone()
                return ActiveEpoch(
                    id=str(row[0]), cutoff_at=row[1], state=str(row[2]),
                    baseline_wallet=(
                        Decimal(row[3]) if len(row) > 3 and row[3] is not None else None
                    ),
                    risk_timezone=(
                        str(timezone_row[0])
                        if timezone_row and timezone_row[0] else "UTC"
                    ),
                )

    def ensure_spot_reconstruction_epoch(self, pool_id: str) -> ActiveEpoch:
        """Create or resume the one protected null-baseline Spot epoch."""
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT id::text, cutoff_at, state
                      FROM public.ensure_approved_spot_accounting_epoch(%s)
                    """,
                    (pool_id,),
                )
                row = cur.fetchone()
                if row is None:
                    raise RuntimeError(
                        "approved Spot accounting epoch bootstrap returned no row"
                    )
                cur.execute(
                    "SELECT risk_timezone FROM public.accounting_epochs WHERE id=%s",
                    (row[0],),
                )
                timezone_row = cur.fetchone()
                return ActiveEpoch(
                    id=str(row[0]), cutoff_at=row[1], state=str(row[2]),
                    risk_timezone=(
                        str(timezone_row[0])
                        if timezone_row and timezone_row[0] else "UTC"
                    ),
                )

    def approved_active_epoch(
        self, pool_id: str, *, pool_kind: str
    ) -> ActiveEpoch | None:
        """Return only an activated epoch backed by complete approved evidence."""
        if pool_kind not in {"FUTURES", "SPOT"}:
            raise ValueError("invalid accounting pool kind")
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT epoch.id::text, epoch.cutoff_at, epoch.state,
                       epoch.baseline_wallet, epoch.tie_out_evidence,
                       snapshot.raw_payload, epoch.baseline_source_hash,
                       snapshot.raw_payload_hash, pool.account_fingerprint
                       , epoch.risk_timezone
                  FROM public.accounting_epochs AS epoch
                  JOIN public.accounting_pools AS pool ON pool.id=epoch.pool_id
                  JOIN public.venue_account_snapshots AS snapshot
                    ON snapshot.id=epoch.baseline_snapshot_id
                   AND snapshot.pool_id=epoch.pool_id
                 WHERE epoch.pool_id=%s
                   AND pool.pool_kind=%s
                   AND epoch.state='ACTIVE'
                   AND epoch.baseline_wallet IS NOT NULL
                   AND epoch.baseline_snapshot_id IS NOT NULL
                   AND epoch.baseline_source_hash IS NOT NULL
                   AND epoch.tie_out_evidence IS NOT NULL
                   AND epoch.activated_at IS NOT NULL
                   AND EXISTS (
                       SELECT 1
                         FROM public.account_reconciliation_runs AS reconciliation
                         JOIN public.venue_account_snapshots AS evidence
                           ON evidence.id=reconciliation.source_snapshot_id
                          AND evidence.pool_id=reconciliation.pool_id
                          AND evidence.epoch_id=reconciliation.epoch_id
                        WHERE reconciliation.epoch_id=epoch.id
                          AND reconciliation.pool_id=epoch.pool_id
                          AND reconciliation.operation_kind='RECONCILIATION'
                          AND reconciliation.status='HEALTHY'
                          AND evidence.freshness_state='FRESH'
                          AND reconciliation.source_fresh_at=evidence.fetched_at
                   )
                """,
                (pool_id, pool_kind),
            )
            row = cur.fetchone()
        if row is None:
            return None
        if self.account_fingerprint is not None and (
            len(row) < 9 or row[8] != self.account_fingerprint
        ):
            raise RuntimeError(
                "active epoch identity differs from current signed Binance account UID"
            )
        return self._validated_ledger_epoch(
            row, pool_kind=pool_kind,
            risk_timezone_index=9 if len(row) > 9 else None,
        )

    def reconstructing_epoch(
        self, pool_id: str, *, pool_kind: str
    ) -> ActiveEpoch | None:
        """Return a reconstruction epoch only when its baseline is immutable."""
        if pool_kind not in {"FUTURES", "SPOT"}:
            raise ValueError("invalid accounting pool kind")
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT epoch.id::text, epoch.cutoff_at, epoch.state,
                       epoch.baseline_wallet, epoch.tie_out_evidence,
                       snapshot.raw_payload, epoch.baseline_source_hash,
                       snapshot.raw_payload_hash
                       , epoch.risk_timezone
                  FROM public.accounting_epochs AS epoch
                  JOIN public.accounting_pools AS pool ON pool.id=epoch.pool_id
                  LEFT JOIN public.venue_account_snapshots AS snapshot
                    ON snapshot.id=epoch.baseline_snapshot_id
                   AND snapshot.pool_id=epoch.pool_id
                 WHERE epoch.pool_id=%s
                   AND pool.pool_kind=%s
                   AND epoch.state='RECONSTRUCTING'
                   AND epoch.is_reconstructed IS TRUE
                   AND epoch.actor='accounting-coordinator'
                   AND epoch.reconstruction_method=CASE pool.pool_kind
                       WHEN 'FUTURES' THEN 'VENUE_INCOME_REPLAY'
                       WHEN 'SPOT' THEN 'VENUE_TRADE_REPLAY'
                   END
                   AND (
                       (
                           epoch.cutoff_at=%s
                           AND epoch.reason=CASE pool.pool_kind
                               WHEN 'FUTURES' THEN 'approved current-era reconstruction'
                               WHEN 'SPOT' THEN 'approved Spot current-era reconstruction'
                           END
                       )
                       OR (
                           epoch.reason =
                               'environment identity upgraded; explicit environment-bound reset required'
                           AND epoch.baseline_wallet IS NULL
                           AND epoch.baseline_snapshot_id IS NULL
                           AND epoch.baseline_source_hash IS NULL
                           AND epoch.tie_out_evidence IS NULL
                       )
                   )
                   AND epoch.activated_at IS NULL
                   AND (
                       (epoch.baseline_wallet IS NULL
                        AND epoch.baseline_snapshot_id IS NULL
                        AND epoch.baseline_source_hash IS NULL
                        AND epoch.tie_out_evidence IS NULL)
                       OR
                       (epoch.baseline_wallet IS NOT NULL
                        AND epoch.baseline_snapshot_id IS NOT NULL
                        AND epoch.baseline_source_hash IS NOT NULL
                        AND epoch.tie_out_evidence IS NOT NULL)
                   )
                """,
                (pool_id, pool_kind, APPROVED_RECONSTRUCTION_CUTOFF),
            )
            row = cur.fetchone()
        return (
            self._validated_ledger_epoch(
                row, pool_kind=pool_kind,
                risk_timezone_index=8 if len(row) > 8 else None,
            )
            if row is not None else None
        )

    @staticmethod
    def _validated_ledger_epoch(
        row, *, pool_kind: str, risk_timezone_index: int | None = None,
    ) -> ActiveEpoch:
        risk_timezone = (
            str(row[risk_timezone_index])
            if risk_timezone_index is not None and row[risk_timezone_index]
            else "UTC"
        )
        if row[6] != row[7]:
            raise RuntimeError("epoch baseline source hash is inconsistent")
        if row[3] is None:
            return ActiveEpoch(
                id=str(row[0]), cutoff_at=row[1], state=str(row[2]),
                baseline_wallet=None,
                risk_timezone=risk_timezone,
            )
        opening_assets: tuple[tuple[str, Decimal], ...] = ()
        opening_costs: tuple[tuple[str, Decimal], ...] = ()
        unknown_basis_assets: tuple[str, ...] = ()
        symbol_registry: tuple[tuple[str, str, str], ...] = ()
        if pool_kind == "SPOT":
            evidence = row[4] if isinstance(row[4], dict) else json.loads(row[4])
            payload = row[5] if isinstance(row[5], dict) else json.loads(row[5])
            raw_assets = evidence.get("spot_opening_assets")
            raw_costs = evidence.get("spot_opening_costs")
            raw_basis = evidence.get("spot_opening_cost_basis")
            if not isinstance(raw_assets, dict) or not (
                isinstance(raw_costs, dict) or isinstance(raw_basis, dict)
            ):
                raise RuntimeError("Spot opening assets and costs evidence is required")
            if evidence.get("spot_universe_complete") is not True:
                raise RuntimeError(
                    "Spot reconstruction universe completeness evidence is required"
                )
            raw_registry = evidence.get("spot_symbol_registry")
            if not isinstance(raw_registry, list) or not raw_registry:
                raise RuntimeError(
                    "Spot reconstruction symbol universe registry is required"
                )
            parsed_registry = []
            for market in raw_registry:
                if (
                    not isinstance(market, (list, tuple))
                    or len(market) != 3
                    or not all(isinstance(value, str) and value for value in market)
                ):
                    raise RuntimeError(
                        "Spot reconstruction symbol universe registry is invalid"
                    )
                parsed_registry.append(tuple(market))
            if len({market[0] for market in parsed_registry}) != len(parsed_registry):
                raise RuntimeError(
                    "Spot reconstruction symbol universe registry is ambiguous"
                )
            symbol_registry = tuple(sorted(parsed_registry))
            reset_symbol_universe = payload.get("symbol_universe")
            if reset_symbol_universe is not None:
                if not isinstance(reset_symbol_universe, dict):
                    raise RuntimeError("Spot reset symbol universe evidence is invalid")
                raw_coverage_symbols = reset_symbol_universe.get("coverage_symbols")
                if raw_coverage_symbols is not None:
                    if (
                        not isinstance(raw_coverage_symbols, list)
                        or not raw_coverage_symbols
                        or any(
                            not isinstance(symbol, str)
                            or not symbol
                            or not symbol.isascii()
                            or not symbol.isalnum()
                            or symbol != symbol.upper()
                            for symbol in raw_coverage_symbols
                        )
                        or len(set(raw_coverage_symbols))
                        != len(raw_coverage_symbols)
                    ):
                        raise RuntimeError(
                            "Spot reset coverage symbol evidence is invalid"
                        )
                    registry_by_symbol = {
                        market[0]: market for market in symbol_registry
                    }
                    missing_symbols = (
                        set(raw_coverage_symbols) - set(registry_by_symbol)
                    )
                    if missing_symbols:
                        raise RuntimeError(
                            "Spot reset coverage symbols are absent from the signed universe"
                        )
                    symbol_registry = tuple(
                        registry_by_symbol[symbol]
                        for symbol in sorted(raw_coverage_symbols)
                    )
            if isinstance(raw_basis, dict):
                provenance = evidence.get("spot_symbol_universe_provenance")
                if not isinstance(provenance, dict) or not all(
                    isinstance(provenance.get(key), str) and provenance[key]
                    for key in ("endpoint", "hash", "coverage_required_through")
                ):
                    raise RuntimeError("Spot reset universe provenance is required")
                if set(raw_assets) != set(raw_basis):
                    raise RuntimeError("Spot opening assets and basis must share exact keys")
            elif set(raw_assets) != set(raw_costs):
                raise RuntimeError("Spot opening assets and costs must share exact keys")
            parsed_assets = {}
            parsed_costs = {}
            unknown_assets = []
            for asset in sorted(raw_assets):
                if not isinstance(asset, str) or not asset or asset == "USDT":
                    raise RuntimeError("Spot opening asset identity is invalid")
                quantity = Decimal(str(raw_assets[asset]))
                if not quantity.is_finite() or quantity < 0:
                    raise RuntimeError("Spot opening evidence must be finite and non-negative")
                parsed_assets[asset] = quantity
                if isinstance(raw_basis, dict):
                    basis = raw_basis[asset]
                    if not isinstance(basis, dict) or basis.get("status") not in {"KNOWN", "UNKNOWN"}:
                        raise RuntimeError("Spot opening cost-basis evidence is invalid")
                    if basis["status"] == "UNKNOWN":
                        if basis.get("amount") is not None:
                            raise RuntimeError("unknown Spot basis cannot contain an amount")
                        unknown_assets.append(asset)
                    else:
                        cost = Decimal(str(basis.get("amount")))
                        if not cost.is_finite() or cost < 0:
                            raise RuntimeError("Spot opening cost basis must be finite and non-negative")
                        parsed_costs[asset] = cost
                else:
                    cost = Decimal(str(raw_costs[asset]))
                    if not cost.is_finite() or cost < 0:
                        raise RuntimeError("Spot opening evidence must be finite and non-negative")
                    parsed_costs[asset] = cost
            snapshot_assets = {}
            inventory = payload.get("signed_balances", payload.get("inventory"))
            if not isinstance(inventory, list):
                raise RuntimeError("Spot baseline snapshot inventory is missing")
            for balance in inventory:
                if not isinstance(balance, dict) or not isinstance(balance.get("asset"), str):
                    raise RuntimeError("Spot baseline snapshot inventory is invalid")
                quantity = Decimal(str(balance["free"])) + Decimal(str(balance["locked"]))
                if "total" in balance and quantity != Decimal(str(balance["total"])):
                    raise RuntimeError("Spot signed balance total is inconsistent")
                if quantity and balance["asset"] != "USDT":
                    snapshot_assets[balance["asset"]] = quantity
            if parsed_assets != snapshot_assets:
                raise RuntimeError("Spot opening assets do not match signed baseline snapshot")
            opening_assets = tuple(parsed_assets.items())
            opening_costs = tuple(parsed_costs.items())
            unknown_basis_assets = tuple(unknown_assets)
        return ActiveEpoch(
            id=str(row[0]), cutoff_at=row[1], state=str(row[2]),
            baseline_wallet=Decimal(row[3]),
            risk_timezone=risk_timezone,
            spot_opening_assets=opening_assets,
            spot_opening_costs=opening_costs,
            spot_unknown_basis_assets=unknown_basis_assets,
            spot_symbol_registry=symbol_registry,
        )

    def epoch_baseline_wallet(self, epoch_id: str) -> Decimal | None:
        with self.connection.cursor() as cur:
            cur.execute(
                "SELECT baseline_wallet FROM public.accounting_epochs WHERE id=%s",
                (epoch_id,),
            )
            row = cur.fetchone()
        return Decimal(row[0]) if row and row[0] is not None else None

    def record_daily_baseline(
        self, *, epoch_id: str, risk_date, risk_timezone: str,
        currency: str, asset: str, amount: Decimal,
        reconciliation_run_id: str,
    ) -> str:
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT public.record_accounting_daily_baseline(
                        %s,%s,%s,%s,%s,%s,%s
                    )::text
                    """,
                    (
                        epoch_id, risk_date, risk_timezone, currency, asset,
                        amount, reconciliation_run_id,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    raise RuntimeError("protected daily baseline returned no row")
                return str(row[0])

    def income_watermark(self, pool_id: str, epoch_id: str) -> datetime | None:
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT cursor_event_time
                  FROM public.accounting_ingestion_watermarks
                 WHERE pool_id=%s AND epoch_id=%s AND source_endpoint=%s
                """,
                (pool_id, epoch_id, INCOME_SOURCE),
            )
            row = cur.fetchone()
        return row[0] if row else None

    def append_journal_event(
        self,
        *,
        epoch_id: str,
        source_event_id: int | None,
        event,
    ) -> str:
        """Append one immutable event through revision 012's protected function."""
        postings = json.dumps(
            [posting.payload() for posting in event.postings],
            sort_keys=True,
            separators=(",", ":"),
        )
        event_time = _utc_from_ms(event.event_time_ms)
        with self.connection:
            with self.connection.cursor() as cur:
                if event.reclassifies_identity is not None:
                    if source_event_id is not None or event.amount != 0:
                        raise RuntimeError(
                            "strategy attribution cannot create pool source economics"
                        )
                    cur.execute(
                        """
                        SELECT id::text
                          FROM public.accounting_journal_events
                         WHERE epoch_id=%s AND idempotency_key=%s
                        """,
                        (epoch_id, event.reclassifies_identity),
                    )
                    original = cur.fetchone()
                    if original is None:
                        raise RuntimeError(
                            "reclassified journal event does not exist"
                        )
                    cur.execute(
                        """
                        SELECT public.append_strategy_attribution_event(
                            %s,%s,%s,%s::jsonb
                        )::text
                        """,
                        (epoch_id, str(original[0]), event.idempotency_key, postings),
                    )
                    row = cur.fetchone()
                    if row is None:
                        raise RuntimeError(
                            "protected strategy attribution returned no event"
                        )
                    return str(row[0])
                compensates_event_id = None
                if event.compensates_identity is not None:
                    cur.execute(
                        """
                        SELECT id::text
                          FROM public.accounting_journal_events
                         WHERE epoch_id=%s AND idempotency_key=%s
                        """,
                        (epoch_id, event.compensates_identity),
                    )
                    row = cur.fetchone()
                    if row is None:
                        raise RuntimeError("compensated journal event does not exist")
                    compensates_event_id = str(row[0])
                cur.execute(
                    """
                    SELECT public.append_accounting_journal_event(
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb
                    )::text
                    """,
                    (
                        epoch_id,
                        source_event_id,
                        event.event_type,
                        event.currency,
                        event.asset,
                        event.amount,
                        event.idempotency_key,
                        compensates_event_id,
                        event_time,
                        postings,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    raise RuntimeError("protected journal append returned no event")
                return str(row[0])

    def compensate_attributed_event(
        self, *, epoch_id: str, inverse, root_correction,
    ) -> tuple[str, str]:
        """Append corresponding attribution/source chain corrections atomically."""
        if (
            inverse.event_type != "CORRECTION"
            or root_correction.event_type != "CORRECTION"
            or not inverse.compensates_identity
            or not root_correction.compensates_identity
            or inverse.reclassifies_identity is not None
            or root_correction.reclassifies_identity is not None
        ):
            raise ValueError("invalid attributed compensation pair")
        inverse_postings = json.dumps(
            [posting.payload() for posting in inverse.postings],
            sort_keys=True,
            separators=(",", ":"),
        )
        root_postings = json.dumps(
            [posting.payload() for posting in root_correction.postings],
            sort_keys=True,
            separators=(",", ":"),
        )
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT inverse_event_id::text, root_event_id::text
                      FROM public.append_attributed_event_compensation_pair(
                        %s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s::jsonb
                      )
                    """,
                    (
                        epoch_id, inverse.compensates_identity,
                        root_correction.compensates_identity,
                        inverse.idempotency_key,
                        _utc_from_ms(inverse.event_time_ms), inverse_postings,
                        root_correction.idempotency_key,
                        _utc_from_ms(root_correction.event_time_ms), root_postings,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    raise RuntimeError(
                        "protected attributed compensation returned no events"
                    )
                return str(row[0]), str(row[1])

    def persist_account_snapshot(
        self,
        pool_id: str,
        epoch_id: str | None,
        observation: FuturesAccountObservation | SpotAccountObservation,
        *,
        freshness_state: str,
    ) -> int | None:
        if freshness_state not in {
            "FRESH", "STALE", "MISSING", "INVALID_MODE", "RECONSTRUCTING",
        }:
            raise ValueError("invalid account snapshot freshness state")
        with self.connection:
            with self.connection.cursor() as cur:
                is_spot = isinstance(observation, SpotAccountObservation)
                cur.execute(
                    """
                    INSERT INTO public.venue_account_snapshots
                        (pool_id, epoch_id, source_endpoint, source_event_time,
                         fetched_at, coordinator_revision, raw_payload_hash,
                         account_mode, position_mode, freshness_state, asset,
                         wallet_balance, total_margin_balance,
                         total_unrealized_profit, available_balance,
                         spot_free, spot_locked, raw_payload)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s, %s, %s::jsonb)
                    RETURNING id
                    """,
                    (
                        pool_id,
                        epoch_id,
                        observation.source,
                        _utc_from_ms(observation.source_event_time_ms),
                        _utc_from_ms(observation.fetched_at_ms),
                        self.revision,
                        observation.raw_payload_hash,
                        "CASH" if is_spot else observation.account_mode.upper(),
                        "CASH" if is_spot else observation.position_mode.upper(),
                        freshness_state,
                        observation.asset,
                        None if is_spot else observation.wallet_balance,
                        None if is_spot else observation.total_margin_balance,
                        None if is_spot else observation.total_unrealized_profit,
                        None if is_spot else observation.available_balance,
                        observation.usdt_free if is_spot else None,
                        observation.usdt_locked if is_spot else None,
                        _json_payload(observation),
                    ),
                )
                row = cur.fetchone()
                return int(row[0]) if row else None

    def reconcile_capital_reservations(
        self, *, pool_id: str, epoch_id: str,
    ) -> dict[str, int]:
        """Apply only database-proven reservation transitions after reconciliation."""
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    "SELECT public.read_capital_reservation_reconciliation_candidates(%s,%s)",
                    (pool_id, epoch_id),
                )
                row = cur.fetchone()
        candidates = row[0] if row else []
        if not isinstance(candidates, list):
            raise RuntimeError("protected reservation candidates are malformed")
        reflected = 0
        finalized = 0
        for candidate in candidates:
            if not isinstance(candidate, dict):
                raise RuntimeError("protected reservation candidate is malformed")
            reservation_id = candidate.get("reservation_id")
            if not isinstance(reservation_id, str) or not reservation_id:
                raise RuntimeError("protected reservation identity is malformed")
            if candidate.get("reflect") is True:
                with self.connection:
                    with self.connection.cursor() as cur:
                        cur.execute(
                            "SELECT public.reflect_strategy_reservation_from_reconciliation(%s)",
                            (reservation_id,),
                        )
                        result = cur.fetchone()
                if result and isinstance(result[0], dict) and result[0].get("reflected") is True:
                    reflected += 1
            if candidate.get("finalize") is True:
                with self.connection:
                    with self.connection.cursor() as cur:
                        cur.execute(
                            "SELECT public.finalize_strategy_reservation_terminal(%s)",
                            (reservation_id,),
                        )
                        result = cur.fetchone()
                if (
                    result and isinstance(result[0], dict)
                    and (
                        result[0].get("state") == "RELEASED"
                        or result[0].get("released_remainder") is True
                    )
                ):
                    finalized += 1
        return {
            "candidates": len(candidates),
            "reflected": reflected,
            "finalized": finalized,
        }

    def reconcile_symbol_risk_configuration_leases(
        self, *, pool_id: str, epoch_id: str,
        signed_readback_at: datetime,
    ) -> dict[str, int]:
        """Release only leases proven by the just-persisted signed readback."""
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT public.read_symbol_risk_configuration_release_candidates(
                        %s,%s,%s
                    )
                    """,
                    (pool_id, epoch_id, signed_readback_at),
                )
                row = cur.fetchone()
        candidates = row[0] if row else []
        if not isinstance(candidates, list):
            raise RuntimeError("protected symbol lease candidates are malformed")
        released = 0
        for candidate in candidates:
            if not isinstance(candidate, dict):
                raise RuntimeError("protected symbol lease candidate is malformed")
            lease_id = candidate.get("lease_id")
            generation = candidate.get("fencing_generation")
            if (
                not isinstance(lease_id, str) or not lease_id
                or not isinstance(generation, int) or generation <= 0
            ):
                raise RuntimeError("protected symbol lease identity is malformed")
            with self.connection:
                with self.connection.cursor() as cur:
                    cur.execute(
                        "SELECT public.release_symbol_risk_configuration(%s,%s,%s)",
                        (lease_id, generation, signed_readback_at),
                    )
                    result = cur.fetchone()
            if (
                result and isinstance(result[0], dict)
                and result[0].get("state") == "RELEASED"
            ):
                released += 1
        return {"candidates": len(candidates), "released": released}

    def sweep_expired_symbol_risk_configuration_leases(
        self, *, pool_key: str,
    ) -> int:
        """Fence every expired HELD or MUTATING lease before release handling."""
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    "SELECT public.expire_symbol_risk_configuration_leases(%s)",
                    (pool_key,),
                )
                row = cur.fetchone()
        if row is None or not isinstance(row[0], int) or row[0] < 0:
            raise RuntimeError("protected symbol lease expiry result is malformed")
        return row[0]

    def source_event_ids(
        self, *, pool_id: str, epoch_id: str, identities: Iterable[str]
    ) -> dict[str, int]:
        values = tuple(dict.fromkeys(identities))
        if not values:
            return {}
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT venue_identity, id
                  FROM public.venue_account_events
                 WHERE pool_id=%s AND epoch_id=%s
                   AND venue_identity = ANY(%s)
                """,
                (pool_id, epoch_id, list(values)),
            )
            rows = cur.fetchall()
        found = {str(identity): int(event_id) for identity, event_id in rows}
        if set(found) != set(values):
            raise RuntimeError("persisted accounting source event identity is missing")
        return found

    def _advance_ingestion_watermark(
        self,
        cur,
        *,
        pool_id: str,
        epoch_id: str,
        endpoint: str,
        cursor_event_time: datetime,
        overlap_boundary: datetime,
    ):
        cur.execute(
            """
            SELECT * FROM public.advance_accounting_ingestion_watermark(
                %s,%s,%s,%s,%s,%s
            )
            """,
            (
                pool_id,
                epoch_id,
                endpoint,
                cursor_event_time,
                overlap_boundary,
                self.revision,
            ),
        )
        return cur.fetchone()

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
                        ON CONFLICT (pool_id, epoch_id, source_endpoint, venue_identity)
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
                             WHERE pool_id=%s AND epoch_id=%s AND source_endpoint=%s
                               AND venue_identity=%s
                            """,
                            (pool_id, epoch_id, event.source, event.venue_identity),
                        )
                        existing = cur.fetchone()
                        if not existing or existing[0] != event.raw_payload_hash:
                            raise RuntimeError(
                                "conflicting persisted income payload for stable venue identity"
                            )
                self._advance_ingestion_watermark(
                    cur,
                    pool_id=pool_id,
                    epoch_id=epoch_id,
                    endpoint=INCOME_SOURCE,
                    cursor_event_time=covered_through,
                    overlap_boundary=overlap_boundary,
                )

    def persist_spot_batch(
        self, *, pool_id: str, epoch_id: str,
        trades: Iterable[SpotTradeEvent],
        cashflows: Iterable[CashflowEvent], journal_events: Iterable,
        coverage: Mapping[str, tuple[int, int]],
    ) -> dict[str, int]:
        """Persist raw sources and complete-source coverage in one transaction."""
        del journal_events
        sources = tuple(trades) + tuple(cashflows)
        unique = {}
        for source in sources:
            prior = unique.get(source.venue_identity)
            if prior and prior.raw_payload_hash != source.raw_payload_hash:
                raise RuntimeError("conflicting Spot source payload")
            unique[source.venue_identity] = source
        ids = {}
        with self.connection:
            with self.connection.cursor() as cur:
                for source in sorted(
                    unique.values(),
                    key=lambda item: (item.event_time_ms, item.venue_identity),
                ):
                    is_trade = isinstance(source, SpotTradeEvent)
                    amount = (
                        source.quantity if source.is_buyer else -source.quantity
                    ) if is_trade else source.amount
                    asset = source.base_asset if is_trade else source.asset
                    event_type = "SPOT_TRADE" if is_trade else source.event_type
                    cur.execute(
                        """
                        INSERT INTO public.venue_account_events
                            (pool_id, epoch_id, source_endpoint, event_type, asset,
                             symbol, venue_transaction_id, venue_identity,
                             event_time, amount, fetched_at, raw_payload_hash,
                             raw_payload)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
                        ON CONFLICT (pool_id, epoch_id, source_endpoint, venue_identity)
                        DO NOTHING RETURNING id, raw_payload_hash
                        """,
                        (
                            pool_id, epoch_id, source.source, event_type, asset,
                            source.symbol if is_trade else None,
                            source.trade_id if is_trade else source.venue_transaction_id,
                            source.venue_identity, _utc_from_ms(source.event_time_ms),
                            amount, _utc_from_ms(source.fetched_at_ms),
                            source.raw_payload_hash,
                            (
                                _spot_trade_raw_payload(source)
                                if is_trade else _json_payload(source)
                            ),
                        ),
                    )
                    row = cur.fetchone()
                    if row is None:
                        cur.execute(
                            """
                            SELECT id, raw_payload_hash
                              FROM public.venue_account_events
                             WHERE pool_id=%s AND epoch_id=%s AND source_endpoint=%s
                               AND venue_identity=%s
                            """,
                            (pool_id, epoch_id, source.source, source.venue_identity),
                        )
                        row = cur.fetchone()
                    if row is None or row[1] != source.raw_payload_hash:
                        raise RuntimeError("conflicting persisted Spot source payload")
                    ids[source.venue_identity] = int(row[0])
                    if not is_trade:
                        continue
                    for valuation in _spot_valuation_rows(source):
                        valuation_payload = {
                            "parent_identity": valuation["parent_identity"],
                            "valuation_kind": valuation["valuation_kind"],
                            "asset": valuation["asset"],
                            "native_amount": str(valuation["native_amount"]),
                            "usdt_value": str(valuation["usdt_value"]),
                            "valuation_time_ms": valuation["event_time_ms"],
                            "source_rows": valuation["raw_payload"],
                        }
                        cur.execute(
                            """
                            INSERT INTO public.venue_account_events
                                (pool_id, epoch_id, source_endpoint, event_type,
                                 asset, symbol, venue_transaction_id,
                                 venue_identity, event_time, amount, fetched_at,
                                 raw_payload_hash, raw_payload)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                                    %s::jsonb)
                            ON CONFLICT (pool_id, epoch_id, source_endpoint, venue_identity)
                            DO NOTHING RETURNING id, raw_payload_hash
                            """,
                            (
                                pool_id, epoch_id, valuation["source"],
                                valuation["event_type"], valuation["asset"],
                                valuation["symbol"], valuation["trade_id"],
                                valuation["venue_identity"],
                                _utc_from_ms(valuation["event_time_ms"]),
                                valuation["usdt_value"],
                                _utc_from_ms(valuation["fetched_at_ms"]),
                                valuation["raw_payload_hash"],
                                json.dumps(
                                    valuation_payload, sort_keys=True,
                                    separators=(",", ":"),
                                ),
                            ),
                        )
                        valuation_row = cur.fetchone()
                        if valuation_row is None:
                            cur.execute(
                                """
                                SELECT id, raw_payload_hash
                                  FROM public.venue_account_events
                                 WHERE pool_id=%s AND epoch_id=%s AND source_endpoint=%s
                                   AND venue_identity=%s
                                """,
                                (
                                    pool_id, epoch_id, valuation["source"],
                                    valuation["venue_identity"],
                                ),
                            )
                            valuation_row = cur.fetchone()
                        if (
                            valuation_row is None
                            or valuation_row[1]
                            != valuation["raw_payload_hash"]
                        ):
                            raise RuntimeError(
                                "conflicting persisted Spot valuation evidence"
                            )
                for endpoint, (covered_from_ms, covered_through_ms) in sorted(
                    coverage.items()
                ):
                    self._advance_ingestion_watermark(
                        cur,
                        pool_id=pool_id,
                        epoch_id=epoch_id,
                        endpoint=endpoint,
                        cursor_event_time=_utc_from_ms(covered_through_ms),
                        overlap_boundary=_utc_from_ms(covered_from_ms),
                    )
        return ids

    def load_income_sources(self, epoch_id: str) -> tuple[PersistedIncomeSource, ...]:
        """Reload all durable epoch income before deriving missing journal rows."""
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT id, raw_payload
                  FROM public.venue_account_events
                 WHERE epoch_id=%s AND source_endpoint=%s
                 ORDER BY event_time, venue_identity
                """,
                (epoch_id, INCOME_SOURCE),
            )
            rows = cur.fetchall()
        sources = []
        for source_event_id, payload in rows:
            value = payload if isinstance(payload, dict) else json.loads(payload)
            value["amount"] = Decimal(value["amount"])
            sources.append(PersistedIncomeSource(
                int(source_event_id), FuturesIncomeEvent(**value)
            ))
        return tuple(sources)

    def persist_funding_rate_batch(
        self, *, pool_id: str, epoch_id: str,
        events: Iterable[FuturesFundingRateEvent],
    ) -> None:
        """Persist unsigned public rate evidence without advancing signed watermarks."""
        unique = {}
        for event in events:
            prior = unique.get(event.venue_identity)
            if prior and prior.raw_payload_hash != event.raw_payload_hash:
                raise RuntimeError("conflicting funding-rate payload")
            unique[event.venue_identity] = event
        with self.connection:
            with self.connection.cursor() as cur:
                for event in sorted(
                    unique.values(),
                    key=lambda item: (item.event_time_ms, item.venue_identity),
                ):
                    cur.execute(
                        """
                        INSERT INTO public.venue_account_events
                            (pool_id,epoch_id,source_endpoint,event_type,asset,
                             symbol,venue_transaction_id,venue_identity,event_time,
                             amount,fetched_at,raw_payload_hash,raw_payload)
                        VALUES (%s,%s,%s,'FUNDING_RATE','RATE',%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
                        ON CONFLICT (pool_id,epoch_id,source_endpoint,venue_identity)
                        DO NOTHING RETURNING raw_payload_hash
                        """,
                        (
                            pool_id, epoch_id, event.source, event.symbol,
                            str(event.event_time_ms), event.venue_identity,
                            _utc_from_ms(event.event_time_ms), event.funding_rate,
                            _utc_from_ms(event.fetched_at_ms), event.raw_payload_hash,
                            _json_payload(event),
                        ),
                    )
                    inserted = cur.fetchone()
                    if inserted is None:
                        cur.execute(
                            """
                            SELECT raw_payload_hash FROM public.venue_account_events
                             WHERE pool_id=%s AND epoch_id=%s AND source_endpoint=%s
                               AND venue_identity=%s
                            """,
                            (pool_id, epoch_id, event.source, event.venue_identity),
                        )
                        existing = cur.fetchone()
                        if not existing or existing[0] != event.raw_payload_hash:
                            raise RuntimeError("conflicting persisted funding-rate payload")

    def load_exact_funding_rate(
        self, *, epoch_id: str, symbol: str, event_time_ms: int,
    ) -> Decimal | None:
        """Return one exact immutable public rate, failing closed on ambiguity."""
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT amount
                  FROM public.venue_account_events
                 WHERE epoch_id=%s AND source_endpoint=%s
                   AND event_type='FUNDING_RATE' AND symbol=%s
                   AND event_time=%s
                 ORDER BY id
                """,
                (
                    epoch_id, FUNDING_RATE_SOURCE, symbol,
                    _utc_from_ms(event_time_ms),
                ),
            )
            rows = cur.fetchall()
        return Decimal(rows[0][0]) if len(rows) == 1 else None

    def load_unresolved_funding_rate_requests(
        self, epoch_id: str, *, limit: int,
    ) -> tuple[tuple[str, int], ...]:
        """Return bounded durable funding times still lacking exact public rates."""
        if type(limit) is not int or not 0 < limit <= 1000:
            raise ValueError("funding-rate backfill limit must be between 1 and 1000")
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT income.symbol,
                       (extract(epoch FROM income.event_time) * 1000)::bigint
                  FROM public.venue_account_events AS income
                 WHERE income.epoch_id=%s
                   AND income.source_endpoint=%s
                   AND income.event_type='FUNDING_FEE'
                   AND income.symbol IS NOT NULL
                   AND NOT EXISTS (
                       SELECT 1
                         FROM public.venue_account_events AS rate
                        WHERE rate.epoch_id=income.epoch_id
                          AND rate.source_endpoint=%s
                          AND rate.event_type='FUNDING_RATE'
                          AND rate.symbol=income.symbol
                          AND rate.event_time=income.event_time
                   )
                 ORDER BY income.event_time, income.id
                 LIMIT %s
                """,
                (epoch_id, INCOME_SOURCE, FUNDING_RATE_SOURCE, limit),
            )
            rows = cur.fetchall()
        return tuple(dict.fromkeys(
            (str(symbol), int(event_time_ms))
            for symbol, event_time_ms in rows
        ))

    def load_exact_fill_evidence(
        self, *, epoch_id: str, instrument_id: str, venue_trade_id: str,
        venue_order_id: str | None = None,
    ) -> dict | None:
        """Resolve one venue trade through fill -> ENTRY_INTENT identity.

        The native fill row's strategy_id is an NT actor identity and is not
        capital ownership.  The returned strategy_id comes only from the exact
        same-pool/epoch/client/instrument/side ENTRY_INTENT row.
        """
        with self.connection.cursor() as cur:
            cur.execute(
                """
                WITH target_fill AS (
                    SELECT *
                      FROM public.order_events
                     WHERE event_type = 'FILLED'
                       AND epoch_id = %s
                       AND venue_trade_id = %s
                       AND instrument_id = %s
                       AND (%s IS NULL OR venue_order_id = %s)
                ), direct_candidates AS (
                    SELECT intent.strategy_id
                      FROM target_fill AS fill
                      JOIN public.order_events AS intent
                        ON intent.event_type = 'ENTRY_INTENT'
                       AND intent.pool_id = fill.pool_id
                       AND intent.epoch_id = fill.epoch_id
                       AND intent.client_order_id = fill.client_order_id
                       AND intent.instrument_id = fill.instrument_id
                       AND intent.position_side = fill.position_side
                ), position_candidates AS (
                    SELECT intent.strategy_id
                      FROM target_fill AS fill
                      JOIN public.order_events AS opening_fill
                        ON opening_fill.event_type = 'FILLED'
                       AND opening_fill.pool_id = fill.pool_id
                       AND opening_fill.epoch_id = fill.epoch_id
                       AND opening_fill.instrument_id = fill.instrument_id
                       AND opening_fill.position_side = fill.position_side
                       AND (
                            (fill.position_id IS NOT NULL
                             AND opening_fill.position_id = fill.position_id)
                            OR (fill.position_id IS NULL
                                AND fill.venue_position_id IS NOT NULL
                                AND opening_fill.venue_position_id = fill.venue_position_id)
                       )
                      JOIN public.order_events AS intent
                        ON intent.event_type = 'ENTRY_INTENT'
                       AND intent.pool_id = opening_fill.pool_id
                       AND intent.epoch_id = opening_fill.epoch_id
                       AND intent.client_order_id = opening_fill.client_order_id
                       AND intent.instrument_id = opening_fill.instrument_id
                       AND intent.position_side = opening_fill.position_side
                ), direct_owner AS (
                    SELECT min(strategy_id) AS strategy_id,
                           count(DISTINCT strategy_id) AS owner_count
                      FROM direct_candidates
                ), position_owner AS (
                    SELECT min(strategy_id) AS strategy_id,
                           count(DISTINCT strategy_id) AS owner_count
                      FROM position_candidates
                ), exact_owner AS (
                    SELECT CASE
                               WHEN fill.position_id IS NOT NULL
                                 OR fill.venue_position_id IS NOT NULL
                               THEN position_owner.strategy_id
                               ELSE direct_owner.strategy_id
                           END AS strategy_id
                      FROM target_fill AS fill
                      CROSS JOIN direct_owner
                      CROSS JOIN position_owner
                     WHERE (
                         (fill.position_id IS NOT NULL
                          OR fill.venue_position_id IS NOT NULL)
                         AND position_owner.owner_count = 1
                         AND (
                             direct_owner.owner_count = 0
                             OR (
                                 direct_owner.owner_count = 1
                                 AND direct_owner.strategy_id =
                                     position_owner.strategy_id
                             )
                         )
                     ) OR (
                         fill.position_id IS NULL
                         AND fill.venue_position_id IS NULL
                         AND direct_owner.owner_count = 1
                     )
                )
                SELECT exact_owner.strategy_id,
                       fill.client_order_id,
                       fill.venue_order_id,
                       fill.venue_trade_id,
                       fill.instrument_id,
                       fill.position_side,
                       fill.commission_amount,
                       fill.commission_asset,
                       fill.commission_currency,
                       fill.fee_price,
                       fill.fee_price_source,
                       fill.fee_price_at,
                       fill.id,
                       fill.pool_id
                  FROM target_fill AS fill
                  CROSS JOIN exact_owner
                 ORDER BY fill.id
                """,
                (
                    epoch_id, venue_trade_id, instrument_id,
                    venue_order_id, venue_order_id,
                ),
            )
            rows = cur.fetchall()
        if len(rows) != 1:
            return None
        row = rows[0]
        return {
            "strategy_id": str(row[0]),
            "client_order_id": str(row[1]),
            "venue_order_id": str(row[2]),
            "venue_trade_id": str(row[3]),
            "instrument_id": str(row[4]),
            "position_side": str(row[5]),
            "commission_amount": (
                Decimal(row[6]) if row[6] is not None else None
            ),
            "commission_asset": str(row[7]) if row[7] is not None else None,
            "commission_currency": str(row[8]) if row[8] is not None else None,
            "fee_price": Decimal(row[9]) if row[9] is not None else None,
            "fee_price_source": str(row[10]) if row[10] is not None else None,
            "fee_price_at_ms": (
                int(row[11].timestamp() * 1000) if row[11] is not None else None
            ),
            "order_event_id": int(row[12]),
            "pool_id": str(row[13]),
        }

    def record_strategy_spot_buy_lot(
        self, *, epoch_id: str, trade, evidence: dict, cost_amount: Decimal,
        base_quantity: Decimal,
    ) -> str:
        """Append one immutable owned Spot lot through the protected API."""
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT public.record_strategy_spot_buy_lot(
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                    )
                    """,
                    (
                        evidence["pool_id"], epoch_id, evidence["order_event_id"],
                        evidence["strategy_id"], evidence["instrument_id"],
                        trade.base_asset, base_quantity, cost_amount,
                        trade.commission, trade.commission_asset,
                        trade.quote_asset, evidence["client_order_id"],
                        evidence["venue_order_id"], trade.trade_id,
                        _utc_from_ms(trade.event_time_ms),
                    ),
                )
                return str(cur.fetchone()[0])

    def consume_strategy_spot_lots(
        self, *, epoch_id: str, trade, evidence: dict,
        base_quantity: Decimal,
    ) -> Decimal:
        """Consume only exact same-owner current lot tips using DB WAC."""
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT public.consume_strategy_spot_lots(
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                    )
                    """,
                    (
                        evidence["pool_id"], epoch_id, evidence["order_event_id"],
                        evidence["strategy_id"], evidence["instrument_id"],
                        trade.base_asset, base_quantity,
                        evidence["client_order_id"], evidence["venue_order_id"],
                        trade.trade_id, _utc_from_ms(trade.event_time_ms),
                    ),
                )
                sold_cost = Decimal(cur.fetchone()[0])
                cur.execute(
                    "SELECT to_regprocedure("
                    "'public.release_spot_buy_commitments_from_reduction(uuid,uuid,bigint)'"
                    ")"
                )
                if cur.fetchone()[0] is not None:
                    cur.execute(
                        """
                        SELECT public.release_spot_buy_commitments_from_reduction(
                            %s,%s,%s
                        )
                        """,
                        (
                            evidence["pool_id"], epoch_id,
                            evidence["order_event_id"],
                        ),
                    )
                    if cur.fetchone() is None:
                        raise RuntimeError(
                            "protected Spot commitment release returned no result"
                        )
                return sold_cost

    def load_exact_funding_legs(
        self, *, epoch_id: str, symbol: str, event_time_ms: int,
    ) -> tuple[dict, ...] | None:
        """Load a complete exact-time signed-leg set for one funding event."""
        event_time_ns = event_time_ms * 1_000_000
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT funding.id,
                       funding.position_id,
                       funding.strategy_id,
                       funding.instrument_id,
                       funding.pnl_change,
                       funding.position_side,
                       funding.signed_quantity,
                       funding.quantity_at_ns,
                       funding.expected_leg_count,
                       funding.margin_type,
                       funding.evidence_source,
                       ARRAY(
                           SELECT DISTINCT intent.strategy_id
                             FROM public.order_events AS opening_fill
                             JOIN public.order_events AS intent
                               ON intent.event_type = 'ENTRY_INTENT'
                              AND intent.pool_id = opening_fill.pool_id
                              AND intent.epoch_id = opening_fill.epoch_id
                              AND intent.client_order_id = opening_fill.client_order_id
                              AND intent.instrument_id = opening_fill.instrument_id
                              AND intent.position_side = opening_fill.position_side
                            WHERE opening_fill.event_type = 'FILLED'
                              AND opening_fill.epoch_id = %s
                              AND opening_fill.instrument_id = funding.instrument_id
                              AND opening_fill.position_side = funding.position_side
                              AND opening_fill.position_id = funding.position_id
                              AND opening_fill.strategy_id = funding.strategy_id
                            ORDER BY intent.strategy_id
                       ) AS manager_owners
                  FROM public.funding_adjustments AS funding
                 WHERE funding.adjustment_type = 2
                   AND funding.ts_event = %s
                 ORDER BY funding.id
                """,
                (epoch_id, event_time_ns),
            )
            rows = cur.fetchall()

        target_symbol = str(symbol or "").strip().upper()
        matching = tuple(
            row for row in rows
            if _binance_futures_symbol(str(row[3])) == target_symbol
        )
        if not target_symbol or not matching:
            return None
        legs = []
        for row in matching:
            owners = tuple(str(owner) for owner in (row[11] or ()))
            if (
                len(owners) != 1
                or any(row[index] is None for index in range(5, 11))
                or int(row[7]) != event_time_ns
                or int(row[8]) != len(matching)
                or str(row[9]) != "ISOLATED"
                or str(row[10]) != "BINANCE_ACCOUNT_UPDATE_FUNDING_FEE"
            ):
                return None
            legs.append({
                "strategy_id": owners[0],
                "position_side": str(row[5]),
                "signed_quantity": Decimal(row[6]),
            })
        return tuple(legs)

    def advance_spot_watermarks(
        self, *, pool_id: str, epoch_id: str,
        coverage: Mapping[str, tuple[int, int]],
    ) -> None:
        """Idempotently confirm already-safe coverage after reconciliation."""
        with self.connection:
            with self.connection.cursor() as cur:
                for endpoint, (covered_from_ms, covered_through_ms) in sorted(
                    coverage.items()
                ):
                    self._advance_ingestion_watermark(
                        cur,
                        pool_id=pool_id,
                        epoch_id=epoch_id,
                        endpoint=endpoint,
                        cursor_event_time=_utc_from_ms(covered_through_ms),
                        overlap_boundary=_utc_from_ms(covered_from_ms),
                    )

    def spot_watermarks(self, pool_id: str, epoch_id: str) -> dict[str, datetime]:
        """Load durable per-source and per-symbol Spot cursors."""
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT source_endpoint, cursor_event_time
                  FROM public.accounting_ingestion_watermarks
                 WHERE pool_id=%s AND epoch_id=%s
                   AND source_endpoint LIKE 'binance_spot:%%'
                """,
                (pool_id, epoch_id),
            )
            rows = cur.fetchall()
        return {str(endpoint): cursor for endpoint, cursor in rows}

    def spot_symbol_candidates(
        self, pool_id: str, epoch_id: str
    ) -> tuple[tuple[str, str, str], ...]:
        """Return markets observed only in the current environment-bound epoch."""
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT DISTINCT symbol,
                       raw_payload->>'base_asset',
                       raw_payload->>'quote_asset'
                  FROM public.venue_account_events
                 WHERE pool_id=%s AND epoch_id=%s AND event_type='SPOT_TRADE'
                   AND symbol IS NOT NULL
                """,
                (pool_id, epoch_id),
            )
            rows = cur.fetchall()
        candidates = []
        for symbol, base_asset, quote_asset in rows:
            if all(
                isinstance(value, str) and value
                for value in (symbol, base_asset, quote_asset)
            ):
                candidates.append((symbol, base_asset, quote_asset))
        return tuple(sorted(set(candidates)))

    def spot_watermarked_symbols(self, pool_id: str, epoch_id: str) -> set[str]:
        """Return every symbol with durable trade-ingestion progress."""
        prefix = "binance_spot:trades:"
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT source_endpoint
                  FROM public.accounting_ingestion_watermarks
                 WHERE pool_id=%s AND epoch_id=%s
                   AND source_endpoint LIKE 'binance_spot:trades:%%'
                """,
                (pool_id, epoch_id),
            )
            rows = cur.fetchall()
        return {
            str(endpoint)[len(prefix):]
            for (endpoint,) in rows
            if str(endpoint).startswith(prefix) and len(str(endpoint)) > len(prefix)
        }

    def load_spot_sources(self, epoch_id: str):
        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT id, event_type, raw_payload
                 FROM public.venue_account_events
                 WHERE epoch_id=%s
                   AND (event_type IN ('SPOT_TRADE','SPOT_VALUATION')
                        OR event_type IN
                           ('DEPOSIT','WITHDRAWAL','POOL_TRANSFER'))
                 ORDER BY event_time, venue_identity
                """,
                (epoch_id,),
            )
            rows = cur.fetchall()
        sources = []
        trades_by_identity = {}
        valuations_by_identity = {}
        for source_event_id, event_type, payload in rows:
            value = payload if isinstance(payload, dict) else json.loads(payload)
            if event_type == "SPOT_TRADE":
                for field_name in (
                    "quantity", "quote_quantity", "price", "commission"
                ):
                    value[field_name] = Decimal(value[field_name])
                if value.get("commission_quote_value") is not None:
                    value["commission_quote_value"] = Decimal(
                        value["commission_quote_value"]
                    )
                if value.get("quote_usdt_value") is not None:
                    value["quote_usdt_value"] = Decimal(
                        value["quote_usdt_value"]
                    )
                trade = SpotTradeEvent(**value)
                trades_by_identity[trade.venue_identity] = (
                    int(source_event_id), trade,
                )
            elif event_type == "SPOT_VALUATION":
                valuations_by_identity.setdefault(
                    value["parent_identity"], {}
                )[value["valuation_kind"]] = value
            else:
                value["amount"] = Decimal(value["amount"])
                if value.get("principal_amount") is not None:
                    value["principal_amount"] = Decimal(value["principal_amount"])
                value["transaction_fee"] = Decimal(
                    value.get("transaction_fee", "0")
                )
                sources.append(PersistedSpotSource(
                    int(source_event_id), CashflowEvent(**value),
                ))
        for identity, (source_event_id, trade) in trades_by_identity.items():
            valuation = valuations_by_identity.get(identity, {})
            quote = valuation.get("QUOTE_USDT")
            commission = valuation.get("COMMISSION_USDT")
            if quote is not None:
                trade = replace(
                    trade,
                    quote_usdt_value=Decimal(quote["usdt_value"]),
                    quote_valuation_time_ms=int(quote["valuation_time_ms"]),
                    quote_valuation_hash=hashlib.sha256(json.dumps(
                        quote["source_rows"], sort_keys=True,
                        separators=(",", ":"), ensure_ascii=False,
                    ).encode()).hexdigest(),
                    quote_valuation_payload=tuple(quote["source_rows"]),
                )
            if commission is not None:
                trade = replace(
                    trade,
                    commission_quote_value=Decimal(
                        commission["usdt_value"]
                    ),
                    commission_valuation_time_ms=int(
                        commission["valuation_time_ms"]
                    ),
                    commission_valuation_hash=hashlib.sha256(json.dumps(
                        commission["source_rows"], sort_keys=True,
                        separators=(",", ":"), ensure_ascii=False,
                    ).encode()).hexdigest(),
                    commission_valuation_payload=tuple(
                        commission["source_rows"]
                    ),
                )
            sources.append(PersistedSpotSource(source_event_id, trade))
        return tuple(sources)

    def load_journal_events(self, epoch_id: str):
        from ledger import JournalEvent, Posting

        with self.connection.cursor() as cur:
            cur.execute(
                """
                SELECT event.id::text, event.event_type, event.currency,
                       event.asset, event.amount, event.idempotency_key,
                       (extract(epoch FROM event.event_time) * 1000)::bigint,
                       COALESCE(source.venue_identity,
                                source_group.venue_identity),
                       COALESCE(source.raw_payload_hash,
                                source_group.raw_payload_hash),
                       original.idempotency_key,
                       reclassified.idempotency_key
                  FROM public.accounting_journal_events AS event
                  LEFT JOIN public.venue_account_events AS source
                    ON source.id=event.source_event_id
                  LEFT JOIN LATERAL (
                       SELECT candidate.venue_identity,
                              candidate.raw_payload_hash
                         FROM public.venue_account_events AS candidate
                        WHERE candidate.epoch_id=event.epoch_id
                          AND candidate.event_type='SPOT_TRADE'
                          AND pg_catalog.strpos(
                              event.idempotency_key,
                              'venue:' || candidate.venue_identity || ':'
                          )=1
                        ORDER BY length(candidate.venue_identity) DESC
                        LIMIT 1
                  ) AS source_group ON source.id IS NULL
                  LEFT JOIN public.accounting_journal_events AS original
                    ON original.id=event.compensates_event_id
                  LEFT JOIN public.accounting_journal_events AS reclassified
                    ON reclassified.id=event.reclassifies_event_id
                 WHERE event.epoch_id=%s
                 ORDER BY event.event_time, event.idempotency_key
                """,
                (epoch_id,),
            )
            event_rows = cur.fetchall()
            cur.execute(
                """
                SELECT posting.journal_event_id::text, posting.account_scope,
                       posting.account_key, posting.component, posting.amount,
                       posting.currency, posting.asset
                  FROM public.accounting_postings AS posting
                 WHERE posting.epoch_id=%s
                 ORDER BY posting.journal_event_id, posting.id
                """,
                (epoch_id,),
            )
            posting_rows = cur.fetchall()
        postings = {}
        for row in posting_rows:
            postings.setdefault(str(row[0]), []).append(
                Posting(str(row[1]), str(row[2]), str(row[3]), Decimal(row[4]),
                        str(row[5]), str(row[6]))
            )
        return tuple(
            JournalEvent(
                idempotency_key=str(row[5]), event_type=str(row[1]),
                currency=str(row[2]), asset=str(row[3]), amount=Decimal(row[4]),
                event_time_ms=int(row[6]), postings=tuple(postings[str(row[0])]),
                source_identity=str(row[7]) if row[7] is not None else None,
                source_payload_hash=str(row[8]) if row[8] is not None else None,
                compensates_identity=str(row[9]) if row[9] is not None else None,
                reclassifies_identity=str(row[10]) if row[10] is not None else None,
            )
            for row in event_rows
        )

    def record_spot_reconciliation(
        self, *, epoch_id: str, currency: str, asset: str,
        source_snapshot_id: int, expected_amount: Decimal,
        observed_amount: Decimal, source_fresh_at: datetime,
        evidence_watermark: str, status: str,
        entry_authorization_enabled: bool, projection_verified: bool,
    ) -> str:
        if not projection_verified:
            raise RuntimeError("projection rebuild was not verified")
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT public.record_spot_account_reconciliation_run(
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                    )::text
                    """,
                    (
                        epoch_id, currency, asset, source_snapshot_id,
                        expected_amount, observed_amount, source_fresh_at,
                        evidence_watermark, status, entry_authorization_enabled,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    raise RuntimeError("protected Spot reconciliation returned no run")
                return str(row[0])

    def record_futures_reconciliation_with_settlement(
        self, *, epoch_id: str, currency: str, asset: str,
        source_snapshot_id: int, projection_assertion: Decimal,
        source_fresh_at: datetime, income_covered_through: datetime,
        requested_authorization: bool, projection_verified: bool,
    ) -> FuturesSettlementResult:
        if not projection_verified:
            raise RuntimeError("projection rebuild was not verified")
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT * FROM
                     public.record_futures_account_reconciliation_with_settlement(
                        %s,%s,%s,%s,%s,%s,%s,%s
                     )
                    """,
                    (
                        epoch_id, currency, asset, source_snapshot_id,
                        projection_assertion, source_fresh_at,
                        income_covered_through, requested_authorization,
                    ),
                )
                row = cur.fetchone()
                if row is None:
                    raise RuntimeError(
                        "protected Futures reconciliation returned no result"
                    )
                return FuturesSettlementResult(
                    reconciliation_run_id=str(row[0]),
                    effective_status=str(row[1]),
                    settlement_window_id=(
                        str(row[2]) if row[2] is not None else None
                    ),
                    first_seen_at=row[3],
                    deadline_at=row[4],
                    effective_expired=bool(row[5]),
                    block_reason=(str(row[6]) if row[6] is not None else None),
                    entry_authorization_enabled=bool(row[7]),
                    expected_amount=Decimal(row[8]),
                    observed_amount=Decimal(row[9]),
                    difference=Decimal(row[10]),
                    expected_margin=Decimal(row[11]),
                    observed_margin=Decimal(row[12]),
                    margin_difference=Decimal(row[13]),
                    evidence_watermark=str(row[14]),
                )

    def materialize_futures_source_settlement_expiry(
        self, *, pool_id: str, epoch_id: str,
    ) -> FuturesSettlementExpiryResult | None:
        with self.connection:
            with self.connection.cursor() as cur:
                cur.execute(
                    """
                    SELECT * FROM
                     public.materialize_futures_source_settlement_expiry(%s,%s)
                    """,
                    (pool_id, epoch_id),
                )
                row = cur.fetchone()
                if row is None:
                    return None
                return FuturesSettlementExpiryResult(
                    reconciliation_run_id=(
                        str(row[0]) if row[0] is not None else None
                    ),
                    effective_status=str(row[1]),
                    settlement_window_id=(
                        str(row[2]) if row[2] is not None else None
                    ),
                    deadline_at=row[3],
                    block_reason=(str(row[4]) if row[4] is not None else None),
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
        strategy_display_eligible: bool | None = None,
        strategy_display_block_reason: str | None = None,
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
            "strategy_display_eligible": strategy_display_eligible,
            "strategy_display_block_reason": strategy_display_block_reason,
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
