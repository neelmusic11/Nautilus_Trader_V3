"""Isolated reset/reconciliation transport and signed-source orchestration.

The manager receives only the ``accounting_manager`` login.  Every database
mutation below is a call to a fixed SECURITY DEFINER accounting function; this
module never issues raw accounting-table DML and never uses coordinator
ingestion credentials.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
import os
import re
import secrets
from typing import Any, Callable
from uuid import UUID

try:
    import psycopg2
except ImportError:  # pragma: no cover - unavailable behavior is unit tested
    psycopg2 = None

from nui.sdk.accounting_types import FuturesAccountObservation, SpotAccountObservation
from nui.sdk.dsn import DSNUnresolvedError, resolve_dsn
from nui.sdk.risk_calendar import validate_iana_timezone
from nui.sdk.settings import get_settings
from nui.sdk.venue_binance import (
    accounting_account_fingerprint,
    accounting_binance_environment_identity,
    fetch_accounting_futures_account_observation,
    fetch_accounting_spot_account_observation,
    fetch_open_orders,
    fetch_position_details,
    fetch_accounting_spot_symbol_universe,
    resolve_accounting_binance_runtime,
)


_APPLICATION_NAME = "ntv3-accounting-manager"
_MAX_BIGINT = 9223372036854775807
_ALLOCATION_STRATEGY_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_MAX_SOURCE_AGE = timedelta(seconds=30)
_CAPITAL_ADJUSTMENT_RESPONSE_FIELDS = frozenset({
    "preview_id", "preview_token", "pool_id", "epoch_id", "capital_version",
    "capital_hash", "expected_version", "expected_hash", "next_version",
    "targets", "reason", "expires_at", "operator_identity", "economics",
    "journal_event_id", "replayed",
})


def _parse_spot_coverage_symbols(value: str) -> tuple[str, ...] | None:
    """Return the explicitly configured ASCII Spot coverage symbols."""
    if not value.strip():
        return None
    symbols: list[str] = []
    seen: set[str] = set()
    for item in value.split(","):
        fields = tuple(part.strip().upper() for part in item.split(":"))
        if len(fields) != 3 or any(not field or not field.isascii() or not field.isalnum() for field in fields):
            raise RuntimeError(
                "ACCOUNTING_SPOT_MARKETS must be comma-separated SYMBOL:BASE:QUOTE ASCII identifiers"
            )
        symbol = fields[0]
        if symbol in seen:
            raise RuntimeError("ACCOUNTING_SPOT_MARKETS contains a duplicate symbol")
        seen.add(symbol)
        symbols.append(symbol)
    return tuple(symbols)


def _strict_env_bool(name: str) -> bool:
    value = os.environ.get(name, "false").strip().lower()
    if value not in {"true", "false"}:
        raise RuntimeError(f"{name} must be true or false")
    return value == "true"


class AccountingAdminError(RuntimeError):
    """Base class for stable manager-facing accounting failures."""


class AccountingUnavailable(AccountingAdminError):
    """Signed venue truth or the isolated database capability is unavailable."""


class AccountingNotFound(AccountingAdminError):
    """The requested pool or preview does not exist."""


class AccountingConflict(AccountingAdminError):
    """The immutable preview is stale, consumed, expired, or source-drifted."""


@dataclass(frozen=True)
class ResetExecution:
    preview_id: UUID
    preview_token: str
    payload_hash: str
    source_hash: str
    reason: str
    targets: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        if not isinstance(self.preview_id, UUID):
            raise TypeError("preview_id must be a UUID")
        _bounded_text(self.preview_token, "preview_token", maximum=256)
        _sha256_text(self.payload_hash, "payload_hash")
        _sha256_text(self.source_hash, "source_hash")
        _bounded_text(self.reason, "reason", maximum=256)
        canonical = canonical_capital_target_vector(
            capital_version=1,
            targets=[
                {
                    "strategy_id": strategy_id,
                    "target_realized_wallet": target_realized_wallet,
                }
                for strategy_id, target_realized_wallet in self.targets
            ],
        )
        if self.targets != tuple(
            (row["strategy_id"], row["target_realized_wallet"])
            for row in canonical["targets"]
        ):
            raise ValueError("reset targets must be in canonical strategy order")


def _bounded_text(value: object, name: str, *, maximum: int) -> str:
    if type(value) is not str or not value.strip() or value != value.strip():
        raise ValueError(f"{name} must be a non-empty trimmed string")
    if len(value.encode("utf-8")) > maximum:
        raise ValueError(f"{name} is too long")
    return value


def _sha256_text(value: object, name: str) -> str:
    text = _bounded_text(value, name, maximum=64)
    if len(text) != 64 or any(ch not in "0123456789abcdef" for ch in text):
        raise ValueError(f"{name} must be a lowercase SHA-256 hex digest")
    return text


def _decimal_text(value: Decimal) -> str:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError("accounting evidence amount must be a finite Decimal")
    return format(value, "f")


def _canonical(value: object) -> object:
    if isinstance(value, Decimal):
        return _decimal_text(value)
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, tuple):
        return [_canonical(item) for item in value]
    if isinstance(value, list):
        return [_canonical(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _canonical(value[key]) for key in sorted(value)}
    if hasattr(value, "__dataclass_fields__"):
        return {
            name: _canonical(getattr(value, name))
            for name in sorted(value.__dataclass_fields__)
        }
    if value is None or type(value) in {str, int, bool}:
        return value
    raise TypeError(f"unsupported accounting evidence type: {type(value).__name__}")


def _hash(value: object) -> str:
    encoded = json.dumps(
        _canonical(value), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _bounded_capital_adjustment_result(result: object) -> dict[str, Any]:
    if type(result) is not dict:
        raise AccountingUnavailable("capital adjustment response is malformed")
    return {
        key: value for key, value in result.items()
        if key in _CAPITAL_ADJUSTMENT_RESPONSE_FIELDS
    }


def canonical_capital_target_vector(
    *, capital_version: object, targets: object,
) -> dict[str, Any]:
    """Return the exact ASCII, sorted, three-decimal fixed-capital vector."""
    if (
        type(capital_version) is not int
        or capital_version <= 0
        or capital_version > _MAX_BIGINT
    ):
        raise ValueError("capital_version must be a positive BIGINT")
    if type(targets) not in {list, tuple} or not targets:
        raise ValueError("at least one fixed-capital target is required")
    if len(targets) > 256:
        raise ValueError("too many fixed-capital targets")
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in targets:
        if type(item) is not dict or set(item) != {
            "strategy_id", "target_realized_wallet",
        }:
            raise ValueError(
                "target rows require only strategy_id and target_realized_wallet"
            )
        strategy_id = _bounded_text(item["strategy_id"], "strategy_id", maximum=128)
        if _ALLOCATION_STRATEGY_ID.fullmatch(strategy_id) is None:
            raise ValueError("strategy_id must use canonical ASCII identifier text")
        if strategy_id in seen:
            raise ValueError("duplicate strategy target")
        seen.add(strategy_id)
        value = item["target_realized_wallet"]
        if (
            type(value) is not str
            or re.fullmatch(r"(?:0|[1-9][0-9]*)\.[0-9]{3}", value) is None
        ):
            raise ValueError(
                "target_realized_wallet must be a non-negative three-decimal string"
            )
        try:
            amount = Decimal(value)
        except InvalidOperation as exc:  # pragma: no cover - regex is primary guard
            raise ValueError("target_realized_wallet is invalid") from exc
        if not amount.is_finite() or amount < 0:
            raise ValueError("target_realized_wallet must be finite and non-negative")
        normalized.append({
            "strategy_id": strategy_id,
            "target_realized_wallet": value,
        })
    ordered = sorted(normalized, key=lambda row: row["strategy_id"])
    if normalized != ordered:
        raise ValueError("fixed-capital targets must be in canonical strategy order")
    payload = {"capital_version": capital_version, "targets": normalized}
    return {**payload, "capital_hash": _hash(payload)}


def _fixed_reset_payload(
    *, pool_id: str, source: dict[str, Any], reason: str,
    risk_timezone: str, target_vector: dict[str, Any],
) -> dict[str, Any]:
    database_quantum = Decimal("0.000000000000000001")
    reserve_opening = source["baseline"].quantize(
        database_quantum, rounding=ROUND_HALF_UP,
    )
    for row in target_vector["targets"]:
        reserve_opening -= Decimal(row["target_realized_wallet"]).quantize(
            database_quantum, rounding=ROUND_HALF_UP,
        )
    if reserve_opening < 0:
        raise AccountingConflict(
            "fixed reset target total exceeds the signed pool baseline"
        )
    opening_house = [{
        "account_key": "HOUSE/RESERVE", "asset": "USDT",
        "amount": _decimal_text(reserve_opening),
        "cost_basis": {
            "status": "KNOWN", "amount": _decimal_text(reserve_opening),
            "source": "SIGNED_CASH",
        },
    }]
    for item in source["inventory"]:
        opening_house.append({
            "account_key": "HOUSE/UNALLOCATED_ASSETS",
            "asset": item["asset"], "amount": item["amount"],
            "cost_basis": {
                "status": "UNKNOWN", "amount": None,
                "source": "SIGNED_QUANTITY_ONLY",
            },
        })
    return {
        "pool_id": pool_id,
        "mode": source["mode"],
        "baseline": {"asset": "USDT", "amount": _decimal_text(source["baseline"])},
        "inventory": source["inventory"],
        "signed_balances": source["signed_balances"],
        "symbol_universe": source["symbol_universe"],
        "opening_house": opening_house,
        "preconditions": {"fresh": True, "flat": True, "orderless": True},
        "reason": reason,
        "source_hash": source["source_hash"],
        "credential_fingerprint": source["credential_fingerprint"],
        "account_uid": source["account_uid"],
        "binance_environment": source["binance_environment"],
        "risk_timezone": risk_timezone,
        **target_vector,
    }


def _canonical_rows(rows: list[dict]) -> list[dict]:
    canonical = [_canonical(row) for row in rows]
    return sorted(
        canonical,
        key=lambda row: json.dumps(
            row, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        ),
    )


def _load_accounting_manager_dsn() -> str:
    try:
        return resolve_dsn("accounting_manager")
    except DSNUnresolvedError:
        return ""


def _default_connector(dsn: str, **kwargs):
    if psycopg2 is None:
        raise AccountingUnavailable("accounting database driver is unavailable")
    return psycopg2.connect(dsn, **kwargs)


def _database_error(exc: Exception) -> AccountingAdminError:
    code = getattr(exc, "pgcode", None) or getattr(exc, "sqlstate", None)
    if code == "P0002":
        return AccountingNotFound("accounting pool or reset preview was not found")
    if code in {"40001", "55000", "23505", "23514"}:
        return AccountingConflict("accounting evidence changed; refresh preview")
    if code in {"42501", "42883"}:
        return AccountingUnavailable("accounting admin capability is not installed or permitted")
    return AccountingUnavailable("accounting database operation is unavailable")


class AccountingAdminTransport:
    """Fresh bounded connections using only approved accounting functions."""

    def __init__(
        self,
        *,
        dsn_loader: Callable[[], str] = _load_accounting_manager_dsn,
        connector: Callable[..., Any] = _default_connector,
    ) -> None:
        self._dsn_loader = dsn_loader
        self._connector = connector

    def _connect(self):
        dsn = self._dsn_loader()
        if type(dsn) is not str or not dsn.strip():
            raise AccountingUnavailable("accounting manager secret is not configured")
        try:
            connection = self._connector(
                dsn, connect_timeout=2, application_name=_APPLICATION_NAME
            )
        except AccountingAdminError:
            raise
        except Exception as exc:
            raise _database_error(exc) from exc
        if getattr(connection, "autocommit", None) is not False:
            try:
                connection.close()
            except Exception:
                pass
            raise AccountingUnavailable("accounting manager connection is not transactional")
        return connection

    @staticmethod
    def _prepare(cursor) -> None:
        cursor.execute("SET LOCAL statement_timeout = '5s'; SET LOCAL lock_timeout = '2s'")

    def _call(
        self, sql: str, params: tuple, *, write: bool, expect_json=False,
        validator: Callable[[Any], Any] | None = None,
    ):
        connection = self._connect()
        committed = False
        try:
            with connection.cursor() as cursor:
                self._prepare(cursor)
                cursor.execute(sql, params)
                row = cursor.fetchone()
            if type(row) not in {tuple, list} or len(row) != 1:
                raise AccountingUnavailable("accounting function result is malformed")
            value = row[0]
            if expect_json and type(value) is str:
                value = json.loads(value)
            if expect_json and type(value) is not dict:
                raise AccountingUnavailable("accounting read model is malformed")
            if validator is not None:
                value = validator(value)
            if write:
                connection.commit()
                committed = True
            return value
        except AccountingAdminError:
            raise
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise AccountingUnavailable("accounting read model is malformed") from exc
        except Exception as exc:
            raise _database_error(exc) from exc
        finally:
            if not committed:
                try:
                    connection.rollback()
                except Exception:
                    pass
            connection.close()

    def read_pool(self, pool_id: str) -> dict[str, Any]:
        return self._call(
            "SELECT public.read_accounting_admin_pool(%s)", (pool_id,),
            write=False, expect_json=True,
        )

    def read_spot_universe_coverage(
        self, pool_id: str, symbols: list[str],
    ) -> datetime | None:
        value = self._call(
            "SELECT public.read_accounting_spot_universe_coverage(%s,%s::jsonb)",
            (pool_id, json.dumps(symbols, separators=(",", ":"))),
            write=False,
        )
        if value is None:
            return None
        if not isinstance(value, datetime) or value.tzinfo is None:
            raise AccountingUnavailable("Spot universe coverage is malformed")
        return value.astimezone(timezone.utc)

    def create_fixed_preview(self, **kwargs) -> str:
        def validate(value: Any) -> str:
            try:
                return str(UUID(str(value)))
            except (TypeError, ValueError, AttributeError) as exc:
                raise AccountingUnavailable(
                    "accounting reset preview result is malformed"
                ) from exc

        value = self._call(
            "SELECT public.create_fixed_accounting_reset_preview("
            "%s,%s,%s,%s,%s,%s,%s::jsonb)",
            (
                kwargs["pool_id"], kwargs["payload_hash"], kwargs["source_hash"],
                kwargs["operator_identity"], kwargs["preview_token_hash"],
                kwargs["expires_at"], json.dumps(kwargs["audit_payload"], separators=(",", ":")),
            ), write=True, validator=validate,
        )
        return value

    def consume_preview(self, **kwargs) -> bool:
        return bool(self._call(
            "SELECT public.consume_accounting_reset_preview(%s,%s,%s,%s,%s,%s::jsonb)",
            (
                kwargs["preview_id"], kwargs["payload_hash"], kwargs["source_hash"],
                kwargs["operator_identity"], kwargs["preview_token_hash"],
                json.dumps(kwargs["audit_payload"], separators=(",", ":")),
            ), write=True,
        ))

    def fail_preview(self, **kwargs) -> bool:
        return bool(self._call(
            "SELECT public.finish_accounting_reset_preview(%s,%s,%s,'FAILED',%s,%s::jsonb)",
            (
                kwargs["preview_id"], kwargs["operator_identity"],
                kwargs["preview_token_hash"], kwargs["detail"],
                json.dumps(kwargs["audit_payload"], separators=(",", ":")),
            ), write=True,
        ))

    def activate_fixed_reset(self, **kwargs) -> dict[str, Any]:
        expected_preview_id = str(UUID(str(kwargs["preview_id"])))

        def validate(value: Any) -> dict[str, Any]:
            required = {
                "preview_id", "epoch_id", "reconciliation_id", "state",
                "entry_authorization_enabled", "allocation_basis",
                "capital_version", "capital_hash",
            }
            try:
                if type(value) is not dict or set(value) != required:
                    raise ValueError("unexpected reset result fields")
                preview_id = str(UUID(str(value["preview_id"])))
                UUID(str(value["epoch_id"]))
                UUID(str(value["reconciliation_id"]))
                if (
                    preview_id != expected_preview_id
                    or value["state"] != "ACTIVE"
                    or value["entry_authorization_enabled"] is not False
                    or value["allocation_basis"] != "FIXED_AMOUNT"
                    or value["capital_version"] != 1
                    or value["capital_hash"] != kwargs["capital_hash"]
                ):
                    raise ValueError("unexpected reset result state")
            except (TypeError, ValueError, AttributeError) as exc:
                raise AccountingUnavailable(
                    "accounting reset activation result is malformed"
                ) from exc
            return value

        audit_payload = dict(kwargs["audit_payload"])
        audit_payload["risk_timezone"] = kwargs["risk_timezone"]
        return self._call(
            "SELECT public.activate_fixed_accounting_reset("
            "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,"
            "%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s::jsonb)",
            (
                kwargs["preview_id"], kwargs["operator_identity"],
                kwargs["preview_token_hash"], kwargs["source_hash"],
                kwargs["credential_fingerprint"],
                kwargs["source_event_time"], kwargs["fetched_at"],
                kwargs["account_mode"], kwargs["position_mode"],
                kwargs["baseline_amount"], kwargs["asset"], kwargs["spot_usdt_free"],
                kwargs["spot_usdt_locked"],
                json.dumps(kwargs["inventory"], separators=(",", ":")),
                json.dumps(kwargs["signed_balances"], separators=(",", ":")),
                json.dumps(kwargs["symbol_universe"], separators=(",", ":")),
                json.dumps(kwargs["source_payload"], separators=(",", ":")),
                json.dumps(audit_payload, separators=(",", ":")),
                kwargs["capital_version"], kwargs["capital_hash"],
                json.dumps(kwargs["targets"], separators=(",", ":")),
            ), write=True, expect_json=True, validator=validate,
        )

    def read_reconciliation(self, pool_id: str) -> dict[str, Any]:
        return self._call(
            "SELECT public.read_accounting_pool_reconciliation(%s)", (pool_id,),
            write=False, expect_json=True,
        )

    def configure_risk_timezone(
        self, *, risk_timezone: str, actor: str,
    ) -> dict[str, Any]:
        return self._call(
            "SELECT public.set_accounting_risk_timezone(%s,%s,%s::jsonb)",
            (
                risk_timezone,
                actor,
                json.dumps(
                    {"risk_timezone": risk_timezone}, separators=(",", ":")
                ),
            ),
            write=True,
            expect_json=True,
        )

    def create_capital_adjustment_preview(self, **kwargs) -> dict[str, Any]:
        return self._call(
            "SELECT public.create_capital_adjustment_preview("
            "%s,%s,%s,%s::jsonb,%s,%s)",
            (
                kwargs["pool_id"], kwargs["operator_identity"], kwargs["reason"],
                json.dumps(kwargs["targets"], separators=(",", ":")),
                kwargs["preview_token_hash"], kwargs["expires_at"],
            ), write=True, expect_json=True,
        )

    def execute_capital_adjustment(self, **kwargs) -> dict[str, Any]:
        return self._call(
            "SELECT public.execute_capital_adjustment("
            "%s,%s,%s,%s,%s,%s::jsonb)",
            (
                kwargs["pool_id"], kwargs["preview_id"], kwargs["operator_identity"],
                kwargs["preview_token_hash"], kwargs["reason"],
                json.dumps(kwargs["targets"], separators=(",", ":")),
            ), write=True, expect_json=True,
        )

    def fail_capital_adjustment(self, **kwargs) -> bool:
        return bool(self._call(
            "SELECT public.fail_capital_adjustment_preview(%s,%s,%s,%s,%s)",
            (
                kwargs["pool_id"], kwargs["preview_id"],
                kwargs["operator_identity"], kwargs["preview_token_hash"],
                kwargs["detail"],
            ), write=True,
        ))

    def recover_orphaned_reservation(self, **kwargs) -> dict[str, Any]:
        return self._call(
            "SELECT public.recover_orphaned_capital_reservation(%s,%s,%s,%s)",
            (
                kwargs["pool_id"], kwargs["reservation_id"],
                kwargs["operator_identity"], kwargs["reason"],
            ),
            write=True,
            expect_json=True,
        )


class AccountingAdminService:
    """Two-read reset lifecycle with no database transaction around Binance I/O."""

    def __init__(
        self,
        *,
        transport: AccountingAdminTransport | Any,
        fetch_futures_account=fetch_accounting_futures_account_observation,
        fetch_spot_account=fetch_accounting_spot_account_observation,
        fetch_positions=fetch_position_details,
        fetch_open_orders=fetch_open_orders,
        fetch_spot_symbol_universe=fetch_accounting_spot_symbol_universe,
        spot_coverage_symbols: tuple[str, ...] | None = None,
        allow_demo_uncovered_spot_reset: bool = False,
        account_fingerprint=accounting_account_fingerprint,
        clock=lambda: datetime.now(timezone.utc),
        token_factory=lambda: secrets.token_urlsafe(32),
        preview_ttl=timedelta(minutes=5),
    ) -> None:
        if not timedelta(seconds=1) <= preview_ttl <= timedelta(minutes=15):
            raise ValueError("preview_ttl must be between one second and 15 minutes")
        self.transport = transport
        self.fetch_futures_account = fetch_futures_account
        self.fetch_spot_account = fetch_spot_account
        self.fetch_positions = fetch_positions
        self.fetch_open_orders = fetch_open_orders
        self.fetch_spot_symbol_universe = fetch_spot_symbol_universe
        if spot_coverage_symbols is not None:
            if not spot_coverage_symbols or len(set(spot_coverage_symbols)) != len(
                spot_coverage_symbols
            ):
                raise ValueError("Spot coverage symbols must be non-empty and unique")
            if any(
                type(symbol) is not str
                or not symbol
                or not symbol.isascii()
                or not symbol.isalnum()
                or symbol != symbol.upper()
                for symbol in spot_coverage_symbols
            ):
                raise ValueError("Spot coverage symbols must be uppercase ASCII identifiers")
        if type(allow_demo_uncovered_spot_reset) is not bool:
            raise TypeError("allow_demo_uncovered_spot_reset must be a bool")
        self.spot_coverage_symbols = spot_coverage_symbols
        self.allow_demo_uncovered_spot_reset = allow_demo_uncovered_spot_reset
        self.account_fingerprint = account_fingerprint
        self.clock = clock
        self.token_factory = token_factory
        self.preview_ttl = preview_ttl

    def _source(self, pool_id: str) -> dict[str, Any]:
        pool = self.transport.read_pool(pool_id)
        kind = pool.get("pool_kind")
        if kind not in {"FUTURES", "SPOT"}:
            raise AccountingUnavailable("accounting pool read model is malformed")
        account_type = kind.lower()
        identity_observation = self.fetch_spot_account()
        observation = (
            self.fetch_futures_account() if kind == "FUTURES" else identity_observation
        )
        positions = self.fetch_positions(account_type=account_type)
        orders = self.fetch_open_orders(account_type=account_type)
        if (
            not isinstance(identity_observation, SpotAccountObservation)
            or observation is None or positions is None or orders is None
        ):
            raise AccountingUnavailable("fresh signed Binance reset evidence is unavailable")
        runtime = resolve_accounting_binance_runtime()
        binance_environment = accounting_binance_environment_identity(runtime)
        try:
            credential_fingerprint = self.account_fingerprint(
                account_uid=identity_observation.account_uid,
                runtime=runtime,
            )
        except (TypeError, ValueError) as exc:
            raise AccountingUnavailable("signed Binance account UID is invalid") from exc
        if pool.get("account_fingerprint") != credential_fingerprint:
            raise AccountingConflict("accounting pool identity differs from current Binance account")
        now = self.clock().astimezone(timezone.utc)
        fetched_at = datetime.fromtimestamp(observation.fetched_at_ms / 1000, tz=timezone.utc)
        age = now - fetched_at
        if age < timedelta(seconds=-1) or age > _MAX_SOURCE_AGE:
            raise AccountingUnavailable("fresh signed Binance reset evidence is stale")
        if kind == "FUTURES" and positions:
            raise AccountingConflict("accounting reset requires a flat pool")
        if orders:
            raise AccountingConflict("accounting reset requires an orderless pool")
        if kind == "FUTURES":
            if not isinstance(observation, FuturesAccountObservation):
                raise AccountingUnavailable("Futures account evidence is malformed")
            if observation.asset != "USDT" or not observation.single_asset_eligible:
                raise AccountingConflict("Futures reset requires eligible single-asset USDT mode")
            baseline = observation.wallet_balance
            inventory: list[dict[str, str]] = []
            signed_balances: list[dict[str, str]] = []
            symbol_universe = None
            spot_usdt_free = None
            spot_usdt_locked = None
            mode = f"FUTURES_{observation.account_mode.upper()}_{observation.position_mode.upper()}"
            account_mode = observation.account_mode
            position_mode = observation.position_mode
            account_evidence = {
                "source": observation.source,
                "asset": observation.asset,
                "wallet_balance": _decimal_text(observation.wallet_balance),
                "total_margin_balance": _decimal_text(
                    observation.total_margin_balance
                ),
                "total_unrealized_profit": _decimal_text(
                    observation.total_unrealized_profit
                ),
                "available_balance": _decimal_text(observation.available_balance),
                "account_mode": observation.account_mode,
                "position_mode": observation.position_mode,
                "single_asset_eligible": observation.single_asset_eligible,
                "source_event_time_ms": observation.source_event_time_ms,
                "raw_payload_hash": observation.raw_payload_hash,
            }
        else:
            if not isinstance(observation, SpotAccountObservation):
                raise AccountingUnavailable("Spot account evidence is malformed")
            baseline = observation.usdt_free + observation.usdt_locked
            spot_usdt_free = observation.usdt_free
            spot_usdt_locked = observation.usdt_locked
            inventory = sorted([
                {"asset": item.asset, "amount": _decimal_text(item.free + item.locked)}
                for item in observation.inventory if item.free + item.locked != 0
            ], key=lambda item: item["asset"])
            signed_balances = [{
                "asset": "USDT", "free": _decimal_text(observation.usdt_free),
                "locked": _decimal_text(observation.usdt_locked),
                "total": _decimal_text(baseline),
            }] + sorted([{
                "asset": item.asset, "free": _decimal_text(item.free),
                "locked": _decimal_text(item.locked),
                "total": _decimal_text(item.free + item.locked),
            } for item in observation.inventory], key=lambda item: item["asset"])
            markets = self.fetch_spot_symbol_universe()
            if not markets:
                raise AccountingUnavailable("complete Spot symbol-universe evidence is unavailable")
            normalized_markets = []
            for market in markets:
                if (
                    not isinstance(market, (tuple, list)) or len(market) != 4
                    or not all(isinstance(value, str) and value for value in market)
                ):
                    raise AccountingUnavailable("Spot symbol-universe evidence is malformed")
                normalized_markets.append({
                    "symbol": market[0], "base_asset": market[1],
                    "quote_asset": market[2], "status": market[3],
                })
            if len({item["symbol"] for item in normalized_markets}) != len(normalized_markets):
                raise AccountingUnavailable("Spot symbol-universe evidence is ambiguous")
            normalized_markets.sort(key=lambda item: item["symbol"])
            market_symbols = {market["symbol"] for market in normalized_markets}
            coverage_symbols = list(
                self.spot_coverage_symbols
                or sorted(market_symbols)
            )
            missing_coverage_symbols = sorted(
                set(coverage_symbols) - market_symbols
            )
            if missing_coverage_symbols:
                raise AccountingUnavailable(
                    "configured Spot coverage symbols are absent from exchangeInfo: "
                    + ",".join(missing_coverage_symbols)
                )
            universe_payload = {
                "endpoint": "/api/v3/exchangeInfo", "markets": normalized_markets,
            }
            coverage_required_through = datetime.fromtimestamp(
                observation.source_event_time_ms / 1000, tz=timezone.utc,
            )
            coverage_watermark = self.transport.read_spot_universe_coverage(
                pool_id, coverage_symbols,
            )
            coverage_status = "VERIFIED"
            if (
                coverage_watermark is None
                or coverage_watermark < coverage_required_through
            ):
                if (
                    self.allow_demo_uncovered_spot_reset
                    and binance_environment == "demo"
                ):
                    coverage_status = "DEMO_OPERATOR_RESET_EXCEPTION"
                else:
                    raise AccountingUnavailable(
                        "complete durable Spot symbol-universe coverage is missing or regressed"
                    )
            symbol_universe = {
                "complete": True, "endpoint": universe_payload["endpoint"],
                "markets": normalized_markets,
                "provenance_hash": _hash(universe_payload),
                "coverage_required_through": coverage_required_through.isoformat(),
                "coverage_symbols": coverage_symbols,
                "coverage_status": coverage_status,
            }
            mode = "SPOT_CASH"
            account_mode = "cash"
            position_mode = None
            account_evidence = {
                "source": observation.source,
                "asset": observation.asset,
                "source_event_time_ms": observation.source_event_time_ms,
                "raw_payload_hash": observation.raw_payload_hash,
                "signed_balances": signed_balances,
            }
        source_payload = {
            "pool_id": pool_id,
            "pool_kind": kind,
            "venue": "BINANCE",
            "account_evidence": account_evidence,
            "credential_fingerprint": credential_fingerprint,
            "account_uid": identity_observation.account_uid,
            "binance_environment": binance_environment,
            "signed_balances": signed_balances,
            "symbol_universe": symbol_universe,
            "positions": _canonical_rows(positions),
            "open_orders": _canonical_rows(orders),
        }
        return {
            "pool": pool,
            "kind": kind,
            "observation": observation,
            "baseline": baseline,
            "inventory": inventory,
            "signed_balances": signed_balances,
            "symbol_universe": symbol_universe,
            "credential_fingerprint": credential_fingerprint,
            "account_uid": identity_observation.account_uid,
            "binance_environment": binance_environment,
            "spot_usdt_free": spot_usdt_free,
            "spot_usdt_locked": spot_usdt_locked,
            "mode": mode,
            "account_mode": account_mode,
            "position_mode": position_mode,
            "source_payload": _canonical(source_payload),
            "source_hash": _hash(source_payload),
            "source_event_time": datetime.fromtimestamp(
                observation.source_event_time_ms / 1000, tz=timezone.utc
            ),
            "fetched_at": fetched_at,
        }

    def preview_reset(
        self, *, pool_id: str, actor: str, reason: str,
        targets: list[dict[str, str]],
    ) -> dict[str, Any]:
        _bounded_text(actor, "actor", maximum=128)
        _bounded_text(reason, "reason", maximum=256)
        UUID(str(pool_id))
        target_vector = canonical_capital_target_vector(
            capital_version=1, targets=targets,
        )
        source = self._source(pool_id)
        risk_timezone = get_settings().risk_timezone
        payload = _fixed_reset_payload(
            pool_id=pool_id, source=source, reason=reason,
            risk_timezone=risk_timezone, target_vector=target_vector,
        )
        payload_hash = _hash(payload)
        token = self.token_factory()
        _bounded_text(token, "preview_token", maximum=256)
        expires_at = self.clock().astimezone(timezone.utc) + self.preview_ttl
        preview_id = self.transport.create_fixed_preview(
            pool_id=pool_id,
            payload_hash=payload_hash,
            source_hash=source["source_hash"],
            operator_identity=actor,
            preview_token_hash=_hash(token),
            expires_at=expires_at,
            audit_payload={
                "reason": reason, "payload_hash": payload_hash,
                "source_hash": source["source_hash"],
                "risk_timezone": risk_timezone,
                **target_vector,
            },
        )
        return {
            **payload,
            "preview_id": str(preview_id),
            "preview_token": token,
            "payload_hash": payload_hash,
            "expires_at": expires_at.isoformat(),
        }

    def execute_reset(
        self, *, pool_id: str, actor: str, request: ResetExecution
    ) -> dict[str, Any]:
        _bounded_text(actor, "actor", maximum=128)
        _bounded_text(request.reason, "reason", maximum=256)
        UUID(str(pool_id))
        target_vector = canonical_capital_target_vector(
            capital_version=1,
            targets=[
                {
                    "strategy_id": strategy_id,
                    "target_realized_wallet": target_realized_wallet,
                }
                for strategy_id, target_realized_wallet in request.targets
            ],
        )
        token_hash = _hash(request.preview_token)
        consumed = self.transport.consume_preview(
            preview_id=str(request.preview_id), payload_hash=request.payload_hash,
            source_hash=request.source_hash, operator_identity=actor,
            preview_token_hash=token_hash,
            audit_payload={"pool_id": pool_id, "payload_hash": request.payload_hash},
        )
        if consumed is not True:
            raise AccountingConflict("reset preview is expired, changed, or already consumed; refresh preview")
        failure_detail = "final signed evidence unavailable"
        failure_audit: dict[str, Any] | None = None
        try:
            source = self._source(pool_id)
            if source["source_hash"] != request.source_hash:
                failure_detail = "signed source changed after preview"
                failure_audit = {"final_source_hash": source["source_hash"]}
                raise AccountingConflict(
                    "signed Binance evidence changed; refresh preview"
                )
            failure_detail = "reset execution validation failed"
            risk_timezone = get_settings().risk_timezone
            payload = _fixed_reset_payload(
                pool_id=pool_id, source=source, reason=request.reason,
                risk_timezone=risk_timezone, target_vector=target_vector,
            )
            if _hash(payload) != request.payload_hash:
                failure_detail = "reset request differs from preview"
                failure_audit = {"reason": request.reason}
                raise AccountingConflict("reset request differs from preview")
            failure_detail = "activation transaction rolled back"
            failure_audit = None
            return self.transport.activate_fixed_reset(
                preview_id=str(request.preview_id), operator_identity=actor,
                preview_token_hash=token_hash, source_hash=source["source_hash"],
                credential_fingerprint=source["credential_fingerprint"],
                account_uid=source["account_uid"],
                source_event_time=source["source_event_time"], fetched_at=source["fetched_at"],
                account_mode=source["account_mode"], position_mode=source["position_mode"],
                baseline_amount=source["baseline"], asset="USDT",
                spot_usdt_free=source["spot_usdt_free"],
                spot_usdt_locked=source["spot_usdt_locked"],
                inventory=source["inventory"], signed_balances=source["signed_balances"],
                symbol_universe=source["symbol_universe"],
                source_payload=source["source_payload"],
                risk_timezone=risk_timezone,
                entry_authorization_enabled=False,
                **target_vector,
                audit_payload={
                    "pool_id": pool_id, "payload_hash": request.payload_hash,
                    "reason": request.reason,
                    "risk_timezone": risk_timezone,
                    **target_vector,
                },
            )
        except Exception as exc:
            audit_payload = {"pool_id": pool_id}
            if failure_audit is None:
                audit_payload["failure"] = type(exc).__name__
            else:
                audit_payload.update(failure_audit)
            self.transport.fail_preview(
                preview_id=str(request.preview_id), operator_identity=actor,
                preview_token_hash=token_hash, detail=failure_detail,
                audit_payload=audit_payload,
            )
            raise

    def configure_risk_timezone(
        self, *, risk_timezone: str, actor: str,
    ) -> dict[str, Any]:
        value = validate_iana_timezone(risk_timezone)
        _bounded_text(actor, "actor", maximum=128)
        return self.transport.configure_risk_timezone(
            risk_timezone=value, actor=actor,
        )

    def get_reconciliation(self, *, pool_id: str) -> dict[str, Any]:
        UUID(str(pool_id))
        return self.transport.read_reconciliation(pool_id)

    def preview_capital_adjustment(
        self, *, pool_id: str, actor: str, reason: str,
        targets: list[dict[str, str]],
    ) -> dict[str, Any]:
        UUID(str(pool_id))
        _bounded_text(actor, "actor", maximum=128)
        _bounded_text(reason, "reason", maximum=256)
        # This placeholder version is used only for shape/order validation.
        # PostgreSQL owns the authoritative expected/next version and hash.
        if type(targets) not in {list, tuple} or not targets:
            raise ValueError("at least one fixed-capital target is required")
        checked = canonical_capital_target_vector(
            capital_version=1, targets=targets,
        )["targets"]
        token = self.token_factory()
        _bounded_text(token, "preview_token", maximum=256)
        result = self.transport.create_capital_adjustment_preview(
            pool_id=pool_id, operator_identity=actor, reason=reason,
            targets=checked, preview_token_hash=_hash(token),
            expires_at=self.clock().astimezone(timezone.utc) + self.preview_ttl,
        )
        if type(result) is not dict or "preview_id" not in result:
            raise AccountingUnavailable("capital adjustment preview is malformed")
        return {
            **_bounded_capital_adjustment_result(result),
            "preview_token": token,
        }

    def execute_capital_adjustment(
        self, *, pool_id: str, actor: str, reason: str,
        preview_id: UUID, preview_token: str,
        targets: list[dict[str, str]],
    ) -> dict[str, Any]:
        UUID(str(pool_id))
        _bounded_text(actor, "actor", maximum=128)
        _bounded_text(reason, "reason", maximum=256)
        _bounded_text(preview_token, "preview_token", maximum=256)
        checked = canonical_capital_target_vector(
            capital_version=1, targets=targets,
        )["targets"]
        token_hash = _hash(preview_token)
        try:
            return _bounded_capital_adjustment_result(
                self.transport.execute_capital_adjustment(
                pool_id=pool_id, preview_id=str(preview_id), operator_identity=actor,
                preview_token_hash=token_hash, reason=reason, targets=checked,
                )
            )
        except Exception as exc:
            self.transport.fail_capital_adjustment(
                pool_id=pool_id, preview_id=str(preview_id),
                operator_identity=actor, preview_token_hash=token_hash,
                detail=(
                    "capital adjustment transaction rolled back: "
                    f"{type(exc).__name__}"
                ),
            )
            raise

    def recover_orphaned_reservation(
        self, *, pool_id: str, reservation_id: UUID, actor: str, reason: str,
    ) -> dict[str, Any]:
        UUID(str(pool_id))
        UUID(str(reservation_id))
        _bounded_text(actor, "actor", maximum=128)
        _bounded_text(reason, "reason", maximum=256)
        try:
            reservation_mode = get_settings().capital_reservation_mode
        except Exception as exc:
            raise AccountingUnavailable(
                "reservation recovery requires enforce mode",
            ) from exc
        if reservation_mode != "enforce":
            raise AccountingUnavailable("reservation recovery requires enforce mode")
        result = self.transport.recover_orphaned_reservation(
            pool_id=pool_id,
            reservation_id=str(reservation_id),
            operator_identity=actor,
            reason=reason,
        )
        if type(result) is not dict:
            raise AccountingUnavailable("reservation recovery result is malformed")
        return result


_default_service = AccountingAdminService(
    transport=AccountingAdminTransport(),
    spot_coverage_symbols=_parse_spot_coverage_symbols(
        os.environ.get("ACCOUNTING_SPOT_MARKETS", "")
    ),
    allow_demo_uncovered_spot_reset=_strict_env_bool(
        "ACCOUNTING_DEMO_RESET_ALLOW_UNCOVERED_SPOT"
    ),
)
