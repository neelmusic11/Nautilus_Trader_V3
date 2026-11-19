"""Binance Futures venue-truth helper — signed GET /fapi/v2/account.

Used by strategies as the authoritative source for "what does the venue
actually say is open right now" during startup reconciliation. Decouples
the PG orphan-healer (``pg_healer``) from any specific exchange — the
healer takes ``venue_truth_keys`` as plain data; strategies produce that
data by calling ``fetch_open_positions()`` here.

Supports HMAC, Ed25519 and RSA signers — matches the pattern in
``user_data/strategies/_preflight.py`` so behaviour is identical.

Standard library only — no requests/urllib3 dependency.
"""

from __future__ import annotations

import base64
import calendar
from contextvars import ContextVar
import hashlib
import hmac
import json
import logging
import os
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

try:
    from .accounting_types import (
        BinanceCashflowEvent,
        FuturesAccountObservation,
        FuturesFundingRateEvent,
        FuturesIncomeEvent,
        SignedFuturesPositionEvidence,
        SignedOpenOrderEvidence,
        SpotAccountObservation,
        SpotAssetBalance,
        SpotTradeEvent,
    )
except ImportError:  # pragma: no cover - direct SDK module import fallback
    from accounting_types import (
        BinanceCashflowEvent,
        FuturesAccountObservation,
        FuturesFundingRateEvent,
        FuturesIncomeEvent,
        SignedFuturesPositionEvidence,
        SignedOpenOrderEvidence,
        SpotAccountObservation,
        SpotAssetBalance,
        SpotTradeEvent,
    )

try:
    from strategies.shared.symbol_normalization import normalize_logical_symbol
except Exception:  # pragma: no cover - SDK fallback when strategies package absent

    def normalize_logical_symbol(value: str) -> str:
        raw = str(value or "").upper().strip()
        if "." in raw:
            raw = raw.split(".", 1)[0]
        if "-" in raw:
            raw = raw.split("-", 1)[0]
        if raw.endswith("USDT"):
            raw = raw[:-4]
        replacements = {
            "1000PEPE": "PEPE",
            "1000SHIB": "SHIB",
            "1000BONK": "BONK",
            "1000FLOKI": "FLOKI",
            "1000XEC": "XEC",
            "1000LUNC": "LUNC",
            "1000SATS": "SATS",
            "1000RATS": "RATS",
            "1000CAT": "CAT",
            "1000CHEEMS": "CHEEMS",
            "1000000MOG": "MOG",
        }
        raw = replacements.get(raw, raw)
        if raw.startswith("1000000"):
            return raw[7:]
        if raw.startswith("1000"):
            return raw[4:]
        if raw.startswith("1M"):
            return raw[2:]
        return raw


log = logging.getLogger(__name__)

DEMO_BASE_URL = "https://demo-fapi.binance.com"
LIVE_BASE_URL = "https://fapi.binance.com"
DEMO_SPOT_BASE_URL = "https://demo-api.binance.com"
LIVE_SPOT_BASE_URL = "https://api.binance.com"

_SPOT_TRADE_MAX_WINDOW_MS = 24 * 60 * 60 * 1000
_CASHFLOW_MAX_WINDOW_MS = 90 * 24 * 60 * 60 * 1000
_TRANSFER_HORIZON_MS = 184 * 24 * 60 * 60 * 1000

_SPOT_CASH_ASSETS = {
    "USDT",
    "USDC",
    "BUSD",
    "FDUSD",
    "TUSD",
    "DAI",
}

_ACCOUNTING_RATE_LIMIT_SURFACE: ContextVar[bool] = ContextVar(
    "binance_accounting_rate_limit_surface", default=False,
)


@dataclass(frozen=True)
class AccountingBinanceRuntime:
    """Validated mode and endpoint pair shared by accounting adapters."""

    mode: str
    futures_base_url: str
    spot_base_url: str


def _endpoint_mode(url: str) -> str | None:
    hostname = (urlsplit(url).hostname or "").lower().rstrip(".")
    if hostname in {"demo-fapi.binance.com", "demo-api.binance.com"}:
        return "demo"
    if hostname in {"fapi.binance.com", "api.binance.com"}:
        return "live"
    return None


def _normalize_https_base_url(value: str, label: str) -> str:
    parsed = urlsplit(str(value or "").strip())
    if (
        parsed.scheme.lower() != "https" or not parsed.hostname
        or parsed.username is not None or parsed.password is not None
        or parsed.query or parsed.fragment
    ):
        raise RuntimeError(f"{label} Binance URL must be an HTTPS base URL")
    try:
        port = parsed.port
    except ValueError as exc:
        raise RuntimeError(f"{label} Binance URL port is invalid") from exc
    hostname = parsed.hostname.lower().rstrip(".")
    host = f"[{hostname}]" if ":" in hostname else hostname
    netloc = host if port in {None, 443} else f"{host}:{port}"
    path = parsed.path.rstrip("/")
    return urlunsplit(("https", netloc, path, "", ""))


def accounting_binance_environment_identity(
    runtime: AccountingBinanceRuntime | None = None,
) -> str:
    """Return normalized Binance endpoint authority for pool identity."""
    resolved = runtime or resolve_accounting_binance_runtime()
    futures_url = _normalize_https_base_url(
        resolved.futures_base_url, "Futures",
    )
    spot_url = _normalize_https_base_url(resolved.spot_base_url, "Spot")
    if (
        resolved.mode == "demo"
        and futures_url == DEMO_BASE_URL
        and spot_url == DEMO_SPOT_BASE_URL
    ):
        return "demo"
    if (
        resolved.mode == "live"
        and futures_url == LIVE_BASE_URL
        and spot_url == LIVE_SPOT_BASE_URL
    ):
        return "live"
    return f"custom:{resolved.mode}:{futures_url}|{spot_url}"


def resolve_accounting_binance_runtime() -> AccountingBinanceRuntime:
    """Resolve one fail-closed accounting mode and Futures/Spot URL pair.

    When ``ACCOUNTING_BINANCE_MODE`` is present, live accounting never infers
    endpoints: both URLs must be explicitly supplied. This prevents a live
    credential secret from reaching a demo default after only the mode is
    changed. Generic SDK callers without the accounting mode retain the legacy
    canonical defaults. Custom HTTPS gateways are allowed, but canonical
    Binance demo/live endpoints must agree with the selected accounting mode.
    """
    accounting_mode = os.environ.get("ACCOUNTING_BINANCE_MODE", "").strip().lower()
    strategy_mode = os.environ.get("STRATEGY_MODE", "").strip().lower()
    if accounting_mode and strategy_mode and accounting_mode != strategy_mode:
        raise RuntimeError(
            "accounting Binance mode is inconsistent with STRATEGY_MODE"
        )
    mode = (
        accounting_mode
        or strategy_mode
        or os.environ.get("BINANCE_MODE", "").strip().lower()
        or "demo"
    )
    strict_accounting = bool(accounting_mode)
    if strict_accounting and mode not in {"demo", "live"}:
        raise RuntimeError(f"unsupported accounting Binance mode: {mode!r}")
    effective_mode = "live" if mode == "live" else "demo"

    common_url = os.environ.get("BINANCE_BASE_URL", "").strip()
    futures_url = os.environ.get("BINANCE_FAPI_BASE_URL", "").strip() or common_url
    spot_url = os.environ.get("BINANCE_SPOT_BASE_URL", "").strip() or common_url
    if strict_accounting and mode == "live" and (not futures_url or not spot_url):
        raise RuntimeError(
            "live accounting requires explicit Futures and Spot Binance URLs"
        )
    if effective_mode == "live":
        futures_url = futures_url or LIVE_BASE_URL
        spot_url = spot_url or LIVE_SPOT_BASE_URL
    else:
        futures_url = futures_url or DEMO_BASE_URL
        spot_url = spot_url or DEMO_SPOT_BASE_URL

    for label, url in (("Futures", futures_url), ("Spot", spot_url)):
        endpoint_mode = _endpoint_mode(url)
        if strict_accounting and endpoint_mode is not None and endpoint_mode != mode:
            raise RuntimeError(
                f"{label} Binance URL is not valid for {mode} accounting mode"
            )
        _normalize_https_base_url(url, label)

    return AccountingBinanceRuntime(
        mode=mode,
        futures_base_url=_normalize_https_base_url(futures_url, "Futures"),
        spot_base_url=_normalize_https_base_url(spot_url, "Spot"),
    )


class BinanceRateLimitError(RuntimeError):
    """A Binance 429 response with its server-directed retry delay."""

    def __init__(self, retry_after_seconds: float):
        self.retry_after_seconds = max(0.0, float(retry_after_seconds))
        super().__init__(
            f"Binance rate limit; retry after {self.retry_after_seconds:g}s"
        )


def _rate_limit_error(exc: HTTPError) -> BinanceRateLimitError | None:
    if exc.code != 429:
        return None
    raw = exc.headers.get("Retry-After") if exc.headers is not None else None
    delay = 0.0
    if raw:
        try:
            delay = float(raw)
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(raw)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                delay = retry_at.timestamp() - time.time()
            except (TypeError, ValueError, OverflowError):
                delay = 0.0
    return BinanceRateLimitError(delay)


# Reverse map: Binance futures ticker → logical symbol used by strategies
# (and stored in PG live_trades.symbol). Must stay in sync with each
# strategy's _FUTURES_SYMBOL_REVERSE. Expand as new 1000-prefix symbols
# are added to strategy universes.
def _strip_usdt(ticker: str) -> str:
    return normalize_logical_symbol(str(ticker or ""))


def _normalise_account_type(account_type: str | None) -> str:
    value = str(account_type or "futures").strip().lower()
    if value in {"spot", "cash"}:
        return "spot"
    if value == "dual":
        return "dual"
    return "futures"


def _default_base_url(
    base_url: str | None = None, account_type: str | None = "futures"
) -> str:
    if base_url:
        return base_url
    account = _normalise_account_type(account_type)
    runtime = resolve_accounting_binance_runtime()
    return (
        runtime.spot_base_url
        if account == "spot"
        else runtime.futures_base_url
    )


def _decimal_field(row: dict, key: str, default: str = "0") -> Decimal:
    value = row.get(key, default)
    try:
        return Decimal(str(value if value is not None else default))
    except (InvalidOperation, ValueError):
        return Decimal(default)


def _futures_position_details(raw_positions: list) -> list[dict] | None:
    out: list[dict] = []
    for row in raw_positions:
        if not isinstance(row, dict):
            continue
        amt = _decimal_field(row, "positionAmt")
        if amt == 0:
            continue
        venue_symbol = str(row.get("symbol", "")).upper()
        logical_symbol = _strip_usdt(venue_symbol)
        if not logical_symbol:
            continue
        direction = "long" if amt > 0 else "short"
        position_side = str(row.get("positionSide") or "BOTH").lower()
        out.append(
            {
                "venue_symbol": venue_symbol,
                "logical_symbol": logical_symbol,
                "direction": direction,
                "position_side": position_side,
                "quantity": abs(amt),
                "entry_price": _decimal_field(row, "entryPrice"),
                "mark_price": _decimal_field(row, "markPrice"),
                "unrealized_pnl": _decimal_field(row, "unRealizedProfit"),
                "leverage": _decimal_field(row, "leverage"),
                "margin_mode": str(row.get("marginType") or "").lower() or None,
                "account_type": "futures",
                "update_time_ms": row.get("updateTime"),
            }
        )
    return out


def _spot_position_details(account: dict) -> list[dict] | None:
    balances = account.get("balances") if isinstance(account, dict) else None
    if not isinstance(balances, list):
        log.warning("[venue_binance] spot account response missing 'balances' key")
        return None

    update_time_ms = account.get("updateTime")
    out: list[dict] = []
    for row in balances:
        if not isinstance(row, dict):
            continue
        asset = str(row.get("asset", "")).upper()
        if not asset or asset in _SPOT_CASH_ASSETS:
            continue
        quantity = _decimal_field(row, "free") + _decimal_field(row, "locked")
        if quantity == 0:
            continue
        out.append(
            {
                "venue_symbol": asset,
                "logical_symbol": asset,
                "direction": "long",
                "position_side": "spot",
                "quantity": quantity,
                "entry_price": Decimal("0"),
                "mark_price": Decimal("0"),
                "unrealized_pnl": Decimal("0"),
                "leverage": Decimal("1"),
                "margin_mode": "cash",
                "account_type": "spot",
                "update_time_ms": update_time_ms,
            }
        )
    return out


def _read_secret(path: str | None) -> str | None:
    if not path:
        return None
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def _make_signer(secret: str) -> tuple[str, Callable[[bytes], str]]:
    if "-----BEGIN" in secret:
        from cryptography.hazmat.primitives.serialization import load_pem_private_key

        pk = load_pem_private_key(secret.encode(), password=None)
        cls = type(pk).__name__
        if "Ed25519" in cls:
            return ("ed25519", lambda data: base64.b64encode(pk.sign(data)).decode())
        if "RSA" in cls:
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import padding

            return (
                "rsa",
                lambda data: base64.b64encode(
                    pk.sign(data, padding.PKCS1v15(), hashes.SHA256())
                ).decode(),
            )
        raise RuntimeError(f"unsupported PEM: {cls}")
    return (
        "hmac",
        lambda data: hmac.new(secret.encode(), data, hashlib.sha256).hexdigest(),
    )


def _signed_get(
    base_url: str,
    api_key: str,
    sign: Callable[[bytes], str],
    path: str,
    params: dict | None = None,
    timeout: float = 10.0,
) -> dict | list:
    p = dict(params or {})
    p["timestamp"] = int(time.time() * 1000)
    # 2026-05-04: bumped from 5000ms; see strategies/shared/signing.py
    p["recvWindow"] = 10000
    qs = urlencode(p)
    sig = sign(qs.encode())
    url = f"{base_url}{path}?{qs}&signature={quote(sig, safe='')}"
    req = Request(url, method="GET", headers={"X-MBX-APIKEY": api_key})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _coordinator_signed_get(*args, **kwargs) -> dict | list:
    """Signed GET that surfaces Binance backoff only to accounting sources."""
    try:
        return _signed_get(*args, **kwargs)
    except HTTPError as exc:
        rate_limit = _rate_limit_error(exc)
        if rate_limit is not None:
            raise rate_limit from exc
        raise


def _signed_delete(
    base_url: str,
    api_key: str,
    sign: Callable[[bytes], str],
    path: str,
    params: dict | None = None,
    timeout: float = 10.0,
) -> dict | list:
    p = dict(params or {})
    p["timestamp"] = int(time.time() * 1000)
    p["recvWindow"] = 10000
    qs = urlencode(p)
    sig = sign(qs.encode())
    url = f"{base_url}{path}?{qs}&signature={quote(sig, safe='')}"
    req = Request(url, method="DELETE", headers={"X-MBX-APIKEY": api_key})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _public_get(
    base_url: str,
    path: str,
    params: dict | None = None,
    timeout: float = 10.0,
) -> dict | list:
    qs = urlencode(dict(params or {}))
    url = f"{base_url}{path}" + (f"?{qs}" if qs else "")
    req = Request(url, method="GET")
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _coordinator_public_get(*args, **kwargs) -> dict | list:
    """Public GET companion used only by accounting source enrichment."""
    try:
        return _public_get(*args, **kwargs)
    except HTTPError as exc:
        rate_limit = _rate_limit_error(exc)
        if rate_limit is not None:
            raise rate_limit from exc
        raise


def _source_signed_get(*args, **kwargs) -> dict | list:
    transport = (
        _coordinator_signed_get
        if _ACCOUNTING_RATE_LIMIT_SURFACE.get() else _signed_get
    )
    return transport(*args, **kwargs)


def _source_public_get(*args, **kwargs) -> dict | list:
    transport = (
        _coordinator_public_get
        if _ACCOUNTING_RATE_LIMIT_SURFACE.get() else _public_get
    )
    return transport(*args, **kwargs)


def _accounting_source_call(function, /, *args, **kwargs):
    token = _ACCOUNTING_RATE_LIMIT_SURFACE.set(True)
    try:
        return function(*args, **kwargs)
    finally:
        _ACCOUNTING_RATE_LIMIT_SURFACE.reset(token)


def load_credentials(
    api_key_path: str | None = "/run/secrets/binance_api_key",
    api_secret_path: str | None = "/run/secrets/binance_api_secret",
    api_key_env: str = "BINANCE_API_KEY",
    api_secret_env: str = "BINANCE_API_SECRET",
) -> tuple[str, str] | None:
    """Load api-key + api-secret from Docker secret paths or env. Returns None on miss."""
    import os

    key = _read_secret(api_key_path) or os.environ.get(api_key_env, "").strip()
    sec = _read_secret(api_secret_path) or os.environ.get(api_secret_env, "").strip()
    if not key or not sec:
        return None
    return key, sec


def accounting_account_fingerprint(
    *, account_uid: int, account_namespace: str | None = None,
    venue: str = "BINANCE", environment: str | None = None,
    runtime: AccountingBinanceRuntime | None = None,
) -> str:
    """Return the stable venue/environment identity for a signed account UID.

    ``account_namespace`` is accepted as a deployment label for callers and is
    deliberately excluded from the identity key. API-key rotation and deployment
    relabeling therefore cannot split one Binance account into multiple pools,
    while demo/live/custom endpoint authorities can never share a pool.
    """
    if isinstance(account_uid, bool) or not isinstance(account_uid, int) or account_uid <= 0:
        raise ValueError("account_uid must be a positive integer")
    normalized_venue = str(venue or "").strip().upper()
    if not normalized_venue or not normalized_venue.replace("_", "").isalnum():
        raise ValueError("venue must be a normalized identifier")
    if environment is not None and runtime is not None:
        raise ValueError("provide environment or runtime, not both")
    normalized_environment = (
        str(environment).strip()
        if environment is not None
        else accounting_binance_environment_identity(runtime)
    )
    if not normalized_environment:
        raise ValueError("environment must be non-empty")
    return hashlib.sha256(
        (
            f"nt-v3:venue-account:v2:{normalized_venue}:"
            f"{normalized_environment}:{account_uid}"
        ).encode("utf-8")
    ).hexdigest()


def accounting_account_fingerprint_v1(
    *, account_uid: int, account_namespace: str | None = None,
) -> str:
    """Return the exact pre-environment UID identity for safe v1 detection.

    This compatibility value is never suitable for new pools. It exists only
    so the protected database upgrade can prove that an existing pool belongs
    to the same signed Binance UID before binding it to endpoint authority.
    """
    del account_namespace
    if isinstance(account_uid, bool) or not isinstance(account_uid, int) or account_uid <= 0:
        raise ValueError("account_uid must be a positive integer")
    return hashlib.sha256(
        f"nt-v3:binance-account:v1:BINANCE:{account_uid}".encode("utf-8")
    ).hexdigest()


def _canonical_payload_json(payload: object) -> str:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _canonical_payload_hash(payload: object) -> str:
    encoded = _canonical_payload_json(payload).encode()
    return hashlib.sha256(encoded).hexdigest()


def _income_conflict_field_names(previous: dict, current: dict) -> str:
    """Return only JSON-escaped, deterministically sorted changed field names."""
    differing = sorted(
        key
        for key in previous.keys() | current.keys()
        if key not in previous
        or key not in current
        or _canonical_payload_json(previous[key])
        != _canonical_payload_json(current[key])
    )
    return json.dumps(differing, ensure_ascii=True, separators=(",", ":"))


def _strict_decimal(row: dict, key: str) -> Decimal:
    value = row[key]
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a JSON string")
    parsed = Decimal(value)
    if not parsed.is_finite():
        raise ValueError(f"{key} must be finite")
    return parsed


def _strict_unsigned_decimal(
    row: dict, key: str, *, allow_zero: bool = True
) -> Decimal:
    parsed = _strict_decimal(row, key)
    if parsed < 0 or (not allow_zero and parsed == 0):
        raise ValueError(f"{key} must be {'non-negative' if allow_zero else 'positive'}")
    return parsed


def _strict_int(row: dict, key: str) -> int:
    value = row[key]
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{key} must be a non-negative integer")
    return value


def _normalized_open_orders(
    rows: object, *, account_type: str,
) -> tuple[SignedOpenOrderEvidence, ...]:
    if not isinstance(rows, list):
        raise ValueError(f"{account_type} open orders response was not a list")
    normalized = []
    identities: set[tuple[str, str, str]] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"{account_type} open order row was not an object")
        symbol = row.get("symbol")
        client_order_id = row.get("clientOrderId") or row.get("clientAlgoId")
        venue_order_id = row.get("orderId") or row.get("algoId")
        side = row.get("side")
        position_side = row.get("positionSide", "BOTH")
        status = row.get("status") or row.get("orderStatus") or row.get("algoStatus")
        is_algo = "algoId" in row or "clientAlgoId" in row
        close_position = row.get("closePosition", False)
        original_key = (
            "origQty" if "origQty" in row
            else "quantity" if "quantity" in row
            else None
        )
        executed_key = (
            "executedQty" if "executedQty" in row
            else "actualQty" if "actualQty" in row
            else None
        )
        if (
            not isinstance(symbol, str) or not symbol
            or not isinstance(client_order_id, str) or not client_order_id
            or isinstance(venue_order_id, bool)
            or not isinstance(venue_order_id, (int, str))
            or not str(venue_order_id).strip()
            or side not in {"BUY", "SELL"}
            or position_side not in {"BOTH", "LONG", "SHORT"}
            or not isinstance(status, str) or not status
            or not isinstance(close_position, bool)
            or (
                (original_key is None or executed_key is None)
                and not (is_algo and close_position)
            )
        ):
            raise ValueError(f"{account_type} open order identity is incomplete")
        identity = (symbol, client_order_id, str(venue_order_id))
        if identity in identities:
            raise ValueError(f"{account_type} open order identity is duplicated")
        identities.add(identity)
        normalized.append(SignedOpenOrderEvidence(
            symbol=symbol,
            client_order_id=client_order_id,
            venue_order_id=str(venue_order_id),
            side=side,
            position_side=position_side,
            status=status,
            original_quantity=(
                _strict_unsigned_decimal(row, original_key)
                if original_key is not None else None
            ),
            executed_quantity=(
                _strict_unsigned_decimal(row, executed_key)
                if executed_key is not None else None
            ),
            close_position=close_position,
        ))
    return tuple(sorted(
        normalized,
        key=lambda item: (
            item.symbol, item.client_order_id, item.venue_order_id,
        ),
    ))


def _normalized_futures_positions(
    rows: object,
) -> tuple[SignedFuturesPositionEvidence, ...]:
    if not isinstance(rows, list):
        raise ValueError("futures account positions are missing")
    normalized = []
    identities: set[tuple[str, str]] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("futures position row was not an object")
        symbol = row.get("symbol")
        position_side = row.get("positionSide")
        if (
            not isinstance(symbol, str) or not symbol
            or position_side not in {"BOTH", "LONG", "SHORT"}
        ):
            raise ValueError("futures position identity is incomplete")
        leverage_value = row.get("leverage")
        margin_value = row.get("marginType")
        if leverage_value is None and margin_value is not None:
            raise ValueError("futures margin evidence requires leverage")
        quantity = _strict_decimal(row, "positionAmt")
        leverage = None
        margin_mode = None
        if leverage_value is not None:
            leverage = _strict_unsigned_decimal(row, "leverage")
            if leverage == 0:
                if quantity != 0:
                    raise ValueError("open futures position requires positive leverage")
                leverage = None
        if margin_value is not None:
            if not isinstance(margin_value, str) or not margin_value.strip():
                raise ValueError("futures margin mode is invalid")
            margin_mode = margin_value.strip().upper()
            if margin_mode not in {"ISOLATED", "CROSS", "CROSSED"}:
                raise ValueError("futures margin mode is invalid")
            if margin_mode == "CROSSED":
                margin_mode = "CROSS"
        identity = (symbol, position_side)
        if identity in identities:
            raise ValueError("futures position identity is duplicated")
        identities.add(identity)
        normalized.append(SignedFuturesPositionEvidence(
            symbol=symbol,
            position_side=position_side,
            quantity=quantity,
            leverage=leverage,
            margin_mode=margin_mode,
        ))
    return tuple(sorted(
        normalized, key=lambda item: (item.symbol, item.position_side),
    ))


def _validate_futures_position_mode(
    *,
    dual_side: bool,
    open_orders: tuple[SignedOpenOrderEvidence, ...],
    positions: tuple[SignedFuturesPositionEvidence, ...],
) -> None:
    allowed_sides = {"LONG", "SHORT"} if dual_side else {"BOTH"}
    if any(row.position_side not in allowed_sides for row in positions):
        raise ValueError("futures position rows contradict signed position mode")
    if any(row.position_side not in allowed_sides for row in open_orders):
        raise ValueError("futures open order rows contradict signed position mode")


def _valid_account_namespace(value: str) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 128
        and value[0].isalnum()
        and value[0] == value[0].lower()
        and all(
            character in "abcdefghijklmnopqrstuvwxyz0123456789._-"
            for character in value
        )
    )


def _valid_time_window(
    start_time_ms: int,
    end_time_ms: int,
    *,
    now_ms: int,
    max_span_ms: int,
    strict_max_span: bool = False,
) -> bool:
    if any(
        isinstance(value, bool) or not isinstance(value, int)
        for value in (start_time_ms, end_time_ms)
    ):
        return False
    span = end_time_ms - start_time_ms
    return (
        start_time_ms >= 0
        and end_time_ms >= start_time_ms
        and end_time_ms <= now_ms
        and (span < max_span_ms if strict_max_span else span <= max_span_ms)
    )


def _subtract_calendar_months_ms(value_ms: int, months: int) -> int:
    value = datetime.fromtimestamp(value_ms / 1000, tz=timezone.utc)
    month_index = value.year * 12 + value.month - 1 - months
    year, zero_month = divmod(month_index, 12)
    month = zero_month + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return int(value.replace(year=year, month=month, day=day).timestamp() * 1000)


def fetch_spot_symbol_universe(
    *, base_url: str | None = None, timeout: float = 10.0,
) -> tuple[tuple[str, str, str, str], ...] | None:
    """Return every public Spot symbol with its quote asset and current status."""
    try:
        payload = _source_public_get(
            _default_base_url(base_url, "spot"), "/api/v3/exchangeInfo", {},
            timeout=timeout,
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("symbols"), list):
            raise ValueError("Spot exchange metadata is invalid")
        markets = []
        for row in payload["symbols"]:
            if not isinstance(row, dict):
                raise ValueError("Spot exchange symbol metadata is invalid")
            symbol = row.get("symbol")
            base = row.get("baseAsset")
            quote_asset = row.get("quoteAsset")
            status = row.get("status")
            if not all(
                isinstance(value, str) and value
                for value in (symbol, base, quote_asset, status)
            ):
                raise ValueError("Spot exchange symbol metadata is invalid")
            markets.append((symbol, base, quote_asset, status))
        return tuple(sorted(set(markets)))
    except BinanceRateLimitError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] Spot symbol universe unavailable: {exc}")
        return None


def _credentials_and_signer(api_key: str | None, api_secret: str | None):
    if api_key is None or api_secret is None:
        credentials = load_credentials()
        if credentials is None:
            return None
        api_key, api_secret = credentials
    _, sign = _make_signer(api_secret)
    return api_key, sign


def _dedupe_exact(events, *, label: str):
    by_identity = {}
    for event in events:
        prior = by_identity.get(event.venue_identity)
        if prior is not None and prior.raw_payload_hash != event.raw_payload_hash:
            raise ValueError(f"conflicting rows shared a {label} identity")
        by_identity[event.venue_identity] = event
    return sorted(
        by_identity.values(), key=lambda event: (event.event_time_ms, event.venue_identity)
    )


def fetch_futures_account_observation(
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    api_secret: str | None = None,
    timeout: float = 10.0,
) -> FuturesAccountObservation | None:
    """Return exact USD-M Futures account truth, or ``None`` when unprovable."""
    try:
        if api_key is None or api_secret is None:
            creds = load_credentials()
            if creds is None:
                log.info(
                    "[venue_binance] credentials missing — futures observation unavailable"
                )
                return None
            api_key, api_secret = creds
        _, sign = _make_signer(api_secret)
        host = _default_base_url(base_url, "futures")
        regular_open_orders = _source_signed_get(
            host, api_key, sign, "/fapi/v1/openOrders", {}, timeout=timeout
        )
        algo_open_orders = _source_signed_get(
            host, api_key, sign, "/fapi/v1/openAlgoOrders", {}, timeout=timeout
        )
        account = _source_signed_get(
            host, api_key, sign, "/fapi/v2/account", {}, timeout=timeout
        )
        position_mode = _source_signed_get(
            host,
            api_key,
            sign,
            "/fapi/v1/positionSide/dual",
            {},
            timeout=timeout,
        )
        if not all(isinstance(payload, dict) for payload in (account, position_mode)):
            raise ValueError("futures account or mode response was not an object")
        if not isinstance(regular_open_orders, list) or not isinstance(algo_open_orders, list):
            raise ValueError("futures open-order evidence was not a list")

        multi_assets = account.get("multiAssetsMargin")
        dual_side = position_mode.get("dualSidePosition")
        if not isinstance(multi_assets, bool) or not isinstance(dual_side, bool):
            raise ValueError("futures mode evidence is missing or invalid")

        assets = account.get("assets")
        if not isinstance(assets, list):
            raise ValueError("futures account assets are missing")
        usdt_rows = [
            row
            for row in assets
            if isinstance(row, dict) and row.get("asset") == "USDT"
        ]
        if len(usdt_rows) != 1:
            raise ValueError("futures account requires exactly one USDT asset row")

        raw_evidence = {
            "account": account,
            "position_mode": position_mode,
            "regular_open_orders": regular_open_orders,
            "algo_open_orders": algo_open_orders,
        }
        open_orders = _normalized_open_orders(
            regular_open_orders + algo_open_orders, account_type="futures",
        )
        positions = _normalized_futures_positions(account.get("positions"))
        _validate_futures_position_mode(
            dual_side=dual_side, open_orders=open_orders, positions=positions,
        )
        return FuturesAccountObservation(
            source="binance_fapi_v2_account",
            asset="USDT",
            wallet_balance=_strict_decimal(usdt_rows[0], "walletBalance"),
            total_margin_balance=_strict_decimal(account, "totalMarginBalance"),
            total_unrealized_profit=_strict_decimal(account, "totalUnrealizedProfit"),
            available_balance=_strict_decimal(account, "availableBalance"),
            account_mode="multi_assets" if multi_assets else "single_asset",
            position_mode="hedge" if dual_side else "one_way",
            single_asset_eligible=not multi_assets,
            source_event_time_ms=_strict_int(usdt_rows[0], "updateTime"),
            fetched_at_ms=int(time.time() * 1000),
            raw_payload_hash=_canonical_payload_hash(raw_evidence),
            open_orders=open_orders,
            positions=positions,
        )
    except BinanceRateLimitError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] futures observation fetch failed: {exc}")
        return None
    except (InvalidOperation, KeyError, RuntimeError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] futures observation invalid: {exc}")
        return None


def fetch_spot_account_observation(
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    api_secret: str | None = None,
    timeout: float = 10.0,
) -> SpotAccountObservation | None:
    """Return exact Spot USDT cash and unpriced non-USDT inventory."""
    try:
        if api_key is None or api_secret is None:
            creds = load_credentials()
            if creds is None:
                log.info(
                    "[venue_binance] credentials missing — spot observation unavailable"
                )
                return None
            api_key, api_secret = creds
        _, sign = _make_signer(api_secret)
        host = _default_base_url(base_url, "spot")
        account = _source_signed_get(
            host,
            api_key,
            sign,
            "/api/v3/account",
            {},
            timeout=timeout,
        )
        open_order_rows = _source_signed_get(
            host, api_key, sign, "/api/v3/openOrders", {}, timeout=timeout
        )
        if not isinstance(account, dict):
            raise ValueError("spot account response was not an object")
        balances = account.get("balances")
        if not isinstance(balances, list):
            raise ValueError("spot account balances are missing")
        usdt_rows = [
            row
            for row in balances
            if isinstance(row, dict) and row.get("asset") == "USDT"
        ]
        if len(usdt_rows) != 1:
            raise ValueError("spot account requires exactly one USDT balance row")

        inventory: list[SpotAssetBalance] = []
        for row in balances:
            if not isinstance(row, dict):
                raise ValueError("spot balance row was not an object")
            asset = row.get("asset")
            if not isinstance(asset, str) or not asset:
                raise ValueError("spot balance asset is missing")
            if asset == "USDT":
                continue
            inventory.append(
                SpotAssetBalance(
                    asset=asset,
                    free=_strict_decimal(row, "free"),
                    locked=_strict_decimal(row, "locked"),
                )
            )

        account_uid = _strict_int(account, "uid")
        if account_uid <= 0:
            raise ValueError("uid must be a positive integer")
        return SpotAccountObservation(
            account_uid=account_uid,
            source="binance_api_v3_account",
            asset="USDT",
            usdt_free=_strict_decimal(usdt_rows[0], "free"),
            usdt_locked=_strict_decimal(usdt_rows[0], "locked"),
            inventory=tuple(inventory),
            source_event_time_ms=_strict_int(account, "updateTime"),
            fetched_at_ms=int(time.time() * 1000),
            raw_payload_hash=_canonical_payload_hash({
                "account": account, "open_orders": open_order_rows,
            }),
            open_orders=_normalized_open_orders(
                open_order_rows, account_type="spot",
            ),
        )
    except BinanceRateLimitError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] spot observation fetch failed: {exc}")
        return None
    except (InvalidOperation, KeyError, RuntimeError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] spot observation invalid: {exc}")
        return None


def _parse_futures_income_event(
    row: dict,
    fetched_at_ms: int,
    account_namespace: str,
) -> FuturesIncomeEvent:
    income_type = row["incomeType"]
    asset = row["asset"]
    symbol = row.get("symbol")
    transaction_id = row["tranId"]
    trade_id = row.get("tradeId")
    if (
        not isinstance(income_type, str)
        or not income_type
        or income_type[0] not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        or any(
            character not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
            for character in income_type
        )
    ):
        raise ValueError("incomeType is missing or invalid")
    if not isinstance(asset, str) or not asset:
        raise ValueError("asset is missing or invalid")
    if not isinstance(symbol, str):
        raise ValueError("symbol is invalid")
    if (
        isinstance(transaction_id, bool)
        or not isinstance(transaction_id, int)
        or transaction_id < 0
    ):
        raise ValueError("tranId is missing or invalid")
    transaction_id_text = str(transaction_id)
    if trade_id in (None, ""):
        trade_id_text = None
    elif isinstance(trade_id, bool) or not isinstance(trade_id, (str, int)):
        raise ValueError("tradeId is invalid")
    else:
        trade_id_text = str(trade_id).strip()
        if not trade_id_text or not trade_id_text.isdigit():
            raise ValueError("tradeId is invalid")
    return FuturesIncomeEvent(
        source="binance_fapi_v1_income",
        account_namespace=account_namespace,
        income_type=income_type,
        asset=asset,
        symbol=symbol or None,
        venue_transaction_id=transaction_id_text,
        venue_identity=(
            "binance_futures_income:"
            f"{account_namespace}:{income_type}:{transaction_id_text}"
        ),
        event_time_ms=_strict_int(row, "time"),
        fetched_at_ms=fetched_at_ms,
        amount=_strict_decimal(row, "income"),
        raw_payload_hash=_canonical_payload_hash(row),
        venue_trade_id=trade_id_text,
    )


def _parse_futures_funding_rate_event(
    row: dict, fetched_at_ms: int,
) -> FuturesFundingRateEvent:
    symbol = row.get("symbol")
    if (
        not isinstance(symbol, str)
        or not symbol
        or symbol != symbol.upper()
        or not symbol.isalnum()
    ):
        raise ValueError("funding-rate symbol is missing or invalid")
    event_time_ms = _strict_int(row, "fundingTime")
    if event_time_ms < 0:
        raise ValueError("funding time must be non-negative")
    return FuturesFundingRateEvent(
        source="binance_fapi_v1_funding_rate",
        symbol=symbol,
        venue_identity=f"binance_futures_funding_rate:{symbol}:{event_time_ms}",
        event_time_ms=event_time_ms,
        fetched_at_ms=fetched_at_ms,
        funding_rate=_strict_decimal(row, "fundingRate"),
        raw_payload_hash=_canonical_payload_hash(row),
    )


def fetch_futures_funding_rate_events(
    *, symbol: str, start_time_ms: int, end_time_ms: int,
    base_url: str | None = None, limit: int = 1000,
    timeout: float = 10.0,
) -> list[FuturesFundingRateEvent] | None:
    """Fetch unsigned exact funding-rate history; never sends credentials."""
    if (
        not isinstance(symbol, str) or not symbol or symbol != symbol.upper()
        or not symbol.isalnum()
    ):
        raise ValueError("funding-rate symbol is invalid")
    if (
        isinstance(start_time_ms, bool) or not isinstance(start_time_ms, int)
        or isinstance(end_time_ms, bool) or not isinstance(end_time_ms, int)
        or start_time_ms < 0 or end_time_ms < start_time_ms
    ):
        raise ValueError("funding-rate bounds are invalid")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("funding-rate limit must be between 1 and 1000")
    try:
        payload = _source_public_get(
            _default_base_url(base_url, "futures"),
            "/fapi/v1/fundingRate",
            {
                "symbol": symbol, "startTime": start_time_ms,
                "endTime": end_time_ms, "limit": limit,
            },
            timeout=timeout,
        )
        if not isinstance(payload, list):
            raise ValueError("funding-rate response was not a list")
        fetched_at_ms = int(time.time() * 1000)
        events = []
        for row in payload:
            if not isinstance(row, dict):
                raise ValueError("funding-rate row was not an object")
            event = _parse_futures_funding_rate_event(row, fetched_at_ms)
            if event.symbol != symbol or not start_time_ms <= event.event_time_ms <= end_time_ms:
                raise ValueError("funding-rate row fell outside the exact request")
            events.append(event)
        return _dedupe_exact(events, label="funding rate")
    except BinanceRateLimitError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] funding-rate fetch failed: {exc}")
        return None
    except (InvalidOperation, KeyError, RuntimeError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] funding-rate history invalid: {exc}")
        return None


def fetch_futures_income_events(
    *,
    account_namespace: str,
    start_time_ms: int,
    end_time_ms: int,
    base_url: str | None = None,
    api_key: str | None = None,
    api_secret: str | None = None,
    limit: int = 1000,
    timeout: float = 10.0,
) -> list[FuturesIncomeEvent] | None:
    """Exhaust a bounded signed Futures income window without owning a watermark.

    Binance removed the ``page`` parameter from this endpoint. A full response is
    therefore bisected into disjoint inclusive time intervals until each interval
    is provably partial. A full single-millisecond interval fails closed because
    no further gap-free partition is possible. Bounds are limited to a conservative
    last-three-calendar-month horizon documented by Binance.
    """
    if (
        isinstance(start_time_ms, bool)
        or isinstance(end_time_ms, bool)
        or not isinstance(start_time_ms, int)
        or not isinstance(end_time_ms, int)
        or start_time_ms < 0
        or end_time_ms < start_time_ms
    ):
        raise ValueError(
            "income bounds must be non-negative integers with start <= end"
        )
    if (
        not isinstance(account_namespace, str)
        or not 1 <= len(account_namespace) <= 128
        or not account_namespace[0].isalnum()
        or account_namespace[0] != account_namespace[0].lower()
        or any(
            character not in "abcdefghijklmnopqrstuvwxyz0123456789._-"
            for character in account_namespace
        )
    ):
        log.warning("[venue_binance] income account namespace is invalid")
        return None
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        log.warning("[venue_binance] income limit must be an integer from 1 to 1000")
        return None
    now_ms = int(time.time() * 1000)
    if start_time_ms < _subtract_calendar_months_ms(now_ms, 3) or end_time_ms > now_ms:
        log.warning(
            "[venue_binance] income bounds fall outside the three-calendar-month "
            "retrievable horizon"
        )
        return None

    try:
        if api_key is None or api_secret is None:
            creds = load_credentials()
            if creds is None:
                log.info(
                    "[venue_binance] credentials missing — income history unavailable"
                )
                return None
            api_key, api_secret = creds
        _, sign = _make_signer(api_secret)
        host = _default_base_url(base_url, "futures")
        intervals = [(start_time_ms, end_time_ms)]
        events_by_identity: dict[str, FuturesIncomeEvent] = {}
        rows_by_identity: dict[str, dict] = {}

        while intervals:
            interval_start, interval_end = intervals.pop()
            rows = _source_signed_get(
                host,
                api_key,
                sign,
                "/fapi/v1/income",
                {
                    "startTime": interval_start,
                    "endTime": interval_end,
                    "limit": limit,
                },
                timeout=timeout,
            )
            if not isinstance(rows, list):
                raise ValueError("income response was not a list")
            if len(rows) > limit:
                raise ValueError("income response exceeded the requested limit")
            if len(rows) == limit:
                if interval_start == interval_end:
                    log.warning(
                        "[venue_binance] full single-millisecond income interval "
                        "cannot prove completeness"
                    )
                    return None
                midpoint = interval_start + (interval_end - interval_start) // 2
                intervals.append((midpoint + 1, interval_end))
                intervals.append((interval_start, midpoint))
                continue

            fetched_at_ms = int(time.time() * 1000)
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("income row was not an object")
                event = _parse_futures_income_event(
                    row, fetched_at_ms, account_namespace
                )
                if not interval_start <= event.event_time_ms <= interval_end:
                    raise ValueError("income row fell outside the requested interval")
                previous = events_by_identity.get(event.venue_identity)
                if previous is not None:
                    if previous.raw_payload_hash != event.raw_payload_hash:
                        fields = _income_conflict_field_names(
                            rows_by_identity[event.venue_identity], row
                        )
                        raise ValueError(
                            "conflicting rows shared an income identity; "
                            f"differing_fields={fields}"
                        )
                    continue
                events_by_identity[event.venue_identity] = event
                rows_by_identity[event.venue_identity] = row
        return sorted(
            events_by_identity.values(),
            key=lambda event: (event.event_time_ms, event.venue_identity),
        )
    except BinanceRateLimitError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] income history fetch failed: {exc}")
        return None
    except (InvalidOperation, KeyError, RuntimeError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] income history invalid: {exc}")
        return None


def _parse_spot_trade_event(
    row: dict,
    *,
    fetched_at_ms: int,
    account_namespace: str,
    symbol: str,
    base_asset: str,
    quote_asset: str,
) -> SpotTradeEvent:
    if row.get("symbol") != symbol:
        raise ValueError("spot trade symbol differs from the requested symbol")
    trade_id = _strict_int(row, "id")
    order_id = _strict_int(row, "orderId")
    is_buyer = row["isBuyer"]
    is_maker = row["isMaker"]
    if not isinstance(is_buyer, bool) or not isinstance(is_maker, bool):
        raise ValueError("spot trade side/maker evidence is invalid")
    commission_asset = row["commissionAsset"]
    if not isinstance(commission_asset, str) or not commission_asset:
        raise ValueError("spot trade commission asset is invalid")
    identity = f"binance_spot_trade:{account_namespace}:{symbol}:{trade_id}"
    return SpotTradeEvent(
        source="binance_api_v3_my_trades",
        account_namespace=account_namespace,
        symbol=symbol,
        base_asset=base_asset,
        quote_asset=quote_asset,
        trade_id=str(trade_id),
        order_id=str(order_id),
        venue_identity=identity,
        event_time_ms=_strict_int(row, "time"),
        fetched_at_ms=fetched_at_ms,
        is_buyer=is_buyer,
        is_maker=is_maker,
        quantity=_strict_unsigned_decimal(row, "qty", allow_zero=False),
        quote_quantity=_strict_unsigned_decimal(row, "quoteQty"),
        price=_strict_unsigned_decimal(row, "price", allow_zero=False),
        commission=_strict_unsigned_decimal(row, "commission"),
        commission_asset=commission_asset,
        raw_payload_hash=_canonical_payload_hash(row),
    )


def _fetch_spot_usdt_valuation(
    *, host: str, asset: str, amount: Decimal, event_time_ms: int,
    timeout: float,
) -> tuple[Decimal, int, str, list[dict]]:
    """Value an asset from complete public trades at the exact millisecond."""
    if asset == "USDT":
        return amount, event_time_ms, _canonical_payload_hash({"USDT": "1"}), []
    rows = _source_public_get(
        host, "/api/v3/aggTrades", {
            "symbol": f"{asset}USDT",
            "startTime": event_time_ms, "endTime": event_time_ms,
            "limit": 1000,
        }, timeout=timeout,
    )
    if not isinstance(rows, list) or not rows or len(rows) >= 1000:
        raise ValueError("Spot USDT valuation evidence is incomplete")
    total_quantity = Decimal("0")
    total_quote = Decimal("0")
    for row in rows:
        if not isinstance(row, dict) or _strict_int(row, "T") != event_time_ms:
            raise ValueError("Spot USDT valuation timestamp is not exact")
        price = _strict_unsigned_decimal(row, "p", allow_zero=False)
        quantity = _strict_unsigned_decimal(row, "q", allow_zero=False)
        total_quantity += quantity
        total_quote += price * quantity
    price = total_quote / total_quantity
    return (
        amount * price,
        event_time_ms,
        _canonical_payload_hash(rows),
        rows,
    )


def fetch_spot_trade_events(
    *,
    account_namespace: str,
    symbol: str,
    base_asset: str,
    quote_asset: str,
    start_time_ms: int,
    end_time_ms: int,
    base_url: str | None = None,
    api_key: str | None = None,
    api_secret: str | None = None,
    limit: int = 1000,
    timeout: float = 10.0,
) -> list[SpotTradeEvent] | None:
    """Exhaust a signed, at-most-24-hour Spot trade interval by trade ID."""
    now_ms = int(time.time() * 1000)
    valid_symbol = (
        isinstance(symbol, str)
        and 1 <= len(symbol) <= 32
        and symbol == symbol.upper()
        and symbol.isalnum()
    )
    if (
        not _valid_account_namespace(account_namespace)
        or not valid_symbol
        or not all(
            isinstance(asset, str) and asset and asset == asset.upper()
            for asset in (base_asset, quote_asset)
        )
        or not _valid_time_window(
            start_time_ms,
            end_time_ms,
            now_ms=now_ms,
            max_span_ms=_SPOT_TRADE_MAX_WINDOW_MS,
        )
        or isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= 1000
    ):
        log.warning("[venue_binance] invalid Spot trade history bounds")
        return None
    try:
        credentials = _credentials_and_signer(api_key, api_secret)
        if credentials is None:
            return None
        api_key, sign = credentials
        host = _default_base_url(base_url, "spot")
        events = []
        cursor_start_ms = start_time_ms
        prior_page = None
        while True:
            params = {
                "symbol": symbol,
                "startTime": cursor_start_ms,
                "endTime": end_time_ms,
                "limit": limit,
            }
            rows = _source_signed_get(
                host, api_key, sign, "/api/v3/myTrades", params, timeout=timeout
            )
            if not isinstance(rows, list) or len(rows) > limit:
                raise ValueError("Spot trade response is not a bounded list")
            fetched_at_ms = int(time.time() * 1000)
            page = [
                _parse_spot_trade_event(
                    row,
                    fetched_at_ms=fetched_at_ms,
                    account_namespace=account_namespace,
                    symbol=symbol,
                    base_asset=base_asset,
                    quote_asset=quote_asset,
                )
                for row in rows
                if isinstance(row, dict)
            ]
            if len(page) != len(rows):
                raise ValueError("Spot trade row was not an object")
            enriched_page = []
            for event in page:
                if event.quote_asset != "USDT":
                    try:
                        value, valuation_time, valuation_hash, valuation_rows = (
                            _fetch_spot_usdt_valuation(
                                host=host, asset=event.quote_asset,
                                amount=event.quote_quantity,
                                event_time_ms=event.event_time_ms,
                                timeout=timeout,
                            )
                        )
                    except BinanceRateLimitError:
                        raise
                    except (
                        HTTPError, URLError, TimeoutError, OSError,
                        InvalidOperation, KeyError, RuntimeError, TypeError,
                        ValueError,
                    ) as exc:
                        log.warning(
                            "[venue_binance] Spot quote valuation unavailable "
                            f"for {event.venue_identity}: {exc}"
                        )
                    else:
                        event = replace(
                            event, quote_usdt_value=value,
                            quote_valuation_time_ms=valuation_time,
                            quote_valuation_hash=valuation_hash,
                            quote_valuation_payload=tuple(valuation_rows),
                        )
                if (
                    event.commission
                    and event.commission_asset
                    not in {event.base_asset, event.quote_asset}
                ):
                    try:
                        value, valuation_time, valuation_hash, valuation_rows = (
                            _fetch_spot_usdt_valuation(
                                host=host, asset=event.commission_asset,
                                amount=event.commission,
                                event_time_ms=event.event_time_ms,
                                timeout=timeout,
                            )
                        )
                    except BinanceRateLimitError:
                        raise
                    except (
                        HTTPError, URLError, TimeoutError, OSError,
                        InvalidOperation, KeyError, RuntimeError, TypeError,
                        ValueError,
                    ) as exc:
                        log.warning(
                            "[venue_binance] Spot fee valuation unavailable "
                            f"for {event.venue_identity}: {exc}"
                        )
                    else:
                        event = replace(
                            event, commission_quote_value=value,
                            commission_valuation_time_ms=valuation_time,
                            commission_valuation_hash=valuation_hash,
                            commission_valuation_payload=tuple(valuation_rows),
                        )
                enriched_page.append(event)
            page = enriched_page
            if any(not start_time_ms <= event.event_time_ms <= end_time_ms for event in page):
                raise ValueError("Spot trade fell outside the requested interval")
            events.extend(page)
            if len(rows) < limit:
                break
            page_marker = tuple(
                (event.venue_identity, event.raw_payload_hash) for event in page
            )
            if page_marker == prior_page:
                raise ValueError("Spot trade time pagination did not advance")
            prior_page = page_marker
            next_start_ms = max(event.event_time_ms for event in page)
            if next_start_ms < cursor_start_ms:
                raise ValueError("Spot trade time pagination moved backwards")
            cursor_start_ms = next_start_ms
        return _dedupe_exact(events, label="Spot trade")
    except BinanceRateLimitError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] Spot trade history fetch failed: {exc}")
        return None
    except (InvalidOperation, KeyError, RuntimeError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] Spot trade history invalid: {exc}")
        return None


def _parse_cashflow_event(
    row: dict,
    *,
    source: str,
    account_namespace: str,
    event_type: str,
    fetched_at_ms: int,
    id_field: str,
    time_field: str,
    transfer_type: str | None = None,
) -> BinanceCashflowEvent:
    transaction_id = row[id_field]
    if isinstance(transaction_id, bool) or not isinstance(transaction_id, (str, int)):
        raise ValueError("cash-flow transaction identity is invalid")
    transaction_text = str(transaction_id)
    if not transaction_text:
        raise ValueError("cash-flow transaction identity is empty")
    asset = row.get("coin", row.get("asset"))
    if not isinstance(asset, str) or not asset:
        raise ValueError("cash-flow asset is invalid")
    unsigned = _strict_unsigned_decimal(row, "amount")
    fee = (
        _strict_unsigned_decimal(row, "transactionFee")
        if event_type == "WITHDRAWAL" and "transactionFee" in row
        else Decimal("0")
    )
    if event_type == "WITHDRAWAL":
        amount = -(unsigned + fee)
    elif event_type == "POOL_TRANSFER":
        spot_directions = {
            "MAIN_UMFUTURE": Decimal("-1"),
            "UMFUTURE_MAIN": Decimal("1"),
        }
        if transfer_type not in spot_directions:
            raise ValueError("unsupported transfer direction for Spot pool")
        amount = unsigned * spot_directions[transfer_type]
    else:
        amount = unsigned
    raw_time = row[time_field]
    if isinstance(raw_time, str):
        try:
            event_time_ms = int(
                datetime.strptime(raw_time, "%Y-%m-%d %H:%M:%S")
                .replace(tzinfo=timezone.utc)
                .timestamp()
                * 1000
            )
        except ValueError as exc:
            raise ValueError("cash-flow UTC timestamp is invalid") from exc
    else:
        event_time_ms = _strict_int(row, time_field)
    status = row.get("status", "UNKNOWN")
    settled = (
        (event_type == "DEPOSIT" and status == 1)
        or (event_type == "WITHDRAWAL" and status == 6)
        or (event_type == "POOL_TRANSFER" and status == "CONFIRMED")
    )
    pending = (
        (event_type == "DEPOSIT" and status == 0)
        or (event_type == "WITHDRAWAL" and status in {0, 2, 4})
        or (event_type == "POOL_TRANSFER" and status == "PENDING")
    )
    identity_type = transfer_type or event_type.lower()
    identity = f"binance_{identity_type.lower()}:{account_namespace}:{transaction_text}"
    return BinanceCashflowEvent(
        source=source,
        account_namespace=account_namespace,
        event_type=event_type,
        asset=asset,
        amount=amount,
        venue_transaction_id=transaction_text,
        venue_identity=identity,
        event_time_ms=event_time_ms,
        fetched_at_ms=fetched_at_ms,
        raw_payload_hash=_canonical_payload_hash(row),
        status=str(status),
        is_settled=settled,
        is_pending=pending,
        transfer_type=transfer_type,
        principal_amount=unsigned,
        transaction_fee=fee,
    )


def _fetch_offset_cashflows(
    *,
    account_namespace: str,
    start_time_ms: int,
    end_time_ms: int,
    event_type: str,
    path: str,
    source: str,
    base_url: str | None,
    api_key: str | None,
    api_secret: str | None,
    limit: int,
    timeout: float,
) -> list[BinanceCashflowEvent] | None:
    now_ms = int(time.time() * 1000)
    if (
        not _valid_account_namespace(account_namespace)
        or not _valid_time_window(
            start_time_ms,
            end_time_ms,
            now_ms=now_ms,
            max_span_ms=_CASHFLOW_MAX_WINDOW_MS,
            strict_max_span=True,
        )
        or isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= 1000
    ):
        log.warning("[venue_binance] invalid deposit/withdrawal history bounds")
        return None
    try:
        credentials = _credentials_and_signer(api_key, api_secret)
        if credentials is None:
            return None
        api_key, sign = credentials
        offset = 0
        events = []
        while True:
            rows = _source_signed_get(
                _default_base_url(base_url, "spot"), api_key, sign, path,
                {
                    "startTime": start_time_ms,
                    "endTime": end_time_ms,
                    "offset": offset,
                    "limit": limit,
                },
                timeout=timeout,
            )
            if not isinstance(rows, list) or len(rows) > limit:
                raise ValueError("cash-flow response is not a bounded list")
            fetched_at_ms = int(time.time() * 1000)
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("cash-flow row was not an object")
                event = _parse_cashflow_event(
                    row,
                    source=source,
                    account_namespace=account_namespace,
                    event_type=event_type,
                    fetched_at_ms=fetched_at_ms,
                    id_field="id",
                    time_field=(
                        "insertTime" if event_type == "DEPOSIT" else "applyTime"
                    ),
                )
                if not start_time_ms <= event.event_time_ms <= end_time_ms:
                    raise ValueError("cash-flow row fell outside requested interval")
                events.append(event)
            if len(rows) < limit:
                break
            offset += len(rows)
        return _dedupe_exact(events, label=event_type.lower())
    except BinanceRateLimitError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] {event_type.lower()} history fetch failed: {exc}")
        return None
    except (InvalidOperation, KeyError, RuntimeError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] {event_type.lower()} history invalid: {exc}")
        return None


def fetch_deposit_events(
    *, account_namespace: str, start_time_ms: int, end_time_ms: int,
    base_url: str | None = None, api_key: str | None = None,
    api_secret: str | None = None, limit: int = 1000,
    timeout: float = 10.0,
) -> list[BinanceCashflowEvent] | None:
    return _fetch_offset_cashflows(
        account_namespace=account_namespace, start_time_ms=start_time_ms,
        end_time_ms=end_time_ms, event_type="DEPOSIT",
        path="/sapi/v1/capital/deposit/hisrec",
        source="binance_sapi_v1_deposit_history", base_url=base_url,
        api_key=api_key, api_secret=api_secret, limit=limit, timeout=timeout,
    )


def fetch_withdrawal_events(
    *, account_namespace: str, start_time_ms: int, end_time_ms: int,
    base_url: str | None = None, api_key: str | None = None,
    api_secret: str | None = None, limit: int = 1000,
    timeout: float = 10.0,
) -> list[BinanceCashflowEvent] | None:
    return _fetch_offset_cashflows(
        account_namespace=account_namespace, start_time_ms=start_time_ms,
        end_time_ms=end_time_ms, event_type="WITHDRAWAL",
        path="/sapi/v1/capital/withdraw/history",
        source="binance_sapi_v1_withdrawal_history", base_url=base_url,
        api_key=api_key, api_secret=api_secret, limit=limit, timeout=timeout,
    )


def fetch_internal_transfer_events(
    *, account_namespace: str, transfer_type: str,
    start_time_ms: int, end_time_ms: int, base_url: str | None = None,
    api_key: str | None = None, api_secret: str | None = None,
    size: int = 100, timeout: float = 10.0,
) -> list[BinanceCashflowEvent] | None:
    now_ms = int(time.time() * 1000)
    valid_type = (
        isinstance(transfer_type, str)
        and 1 <= len(transfer_type) <= 64
        and transfer_type == transfer_type.upper()
        and all(character in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_" for character in transfer_type)
    )
    if (
        not _valid_account_namespace(account_namespace)
        or not valid_type
        or not _valid_time_window(
            start_time_ms, end_time_ms, now_ms=now_ms,
            max_span_ms=_TRANSFER_HORIZON_MS,
        )
        or start_time_ms < _subtract_calendar_months_ms(now_ms, 6)
        or start_time_ms < _subtract_calendar_months_ms(end_time_ms, 6)
        or isinstance(size, bool)
        or not isinstance(size, int)
        or not 1 <= size <= 100
    ):
        log.warning("[venue_binance] invalid internal-transfer history bounds")
        return None
    try:
        credentials = _credentials_and_signer(api_key, api_secret)
        if credentials is None:
            return None
        api_key, sign = credentials
        current = 1
        events = []
        while True:
            payload = _source_signed_get(
                _default_base_url(base_url, "spot"), api_key, sign,
                "/sapi/v1/asset/transfer",
                {
                    "type": transfer_type, "startTime": start_time_ms,
                    "endTime": end_time_ms, "current": current, "size": size,
                },
                timeout=timeout,
            )
            if not isinstance(payload, dict) or not isinstance(payload.get("rows"), list):
                raise ValueError("internal-transfer response is invalid")
            rows = payload["rows"]
            total = payload.get("total")
            if (
                isinstance(total, bool) or not isinstance(total, int) or total < 0
                or len(rows) > size
            ):
                raise ValueError("internal-transfer count is invalid")
            fetched_at_ms = int(time.time() * 1000)
            for row in rows:
                if not isinstance(row, dict) or row.get("type") != transfer_type:
                    raise ValueError("internal-transfer row type is invalid")
                event = _parse_cashflow_event(
                    row, source="binance_sapi_v1_universal_transfer",
                    account_namespace=account_namespace, event_type="POOL_TRANSFER",
                    fetched_at_ms=fetched_at_ms, id_field="tranId",
                    time_field="timestamp", transfer_type=transfer_type,
                )
                if not start_time_ms <= event.event_time_ms <= end_time_ms:
                    raise ValueError("internal transfer fell outside requested interval")
                events.append(event)
            if current * size >= total:
                break
            if not rows:
                raise ValueError("internal-transfer pagination ended before total")
            current += 1
        return _dedupe_exact(events, label="internal transfer")
    except BinanceRateLimitError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] internal-transfer history fetch failed: {exc}")
        return None
    except (InvalidOperation, KeyError, RuntimeError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] internal-transfer history invalid: {exc}")
        return None


# Accounting-only source adapters opt in to typed 429 propagation.  The
# long-standing SDK entry points above retain their fail-closed ``None`` API.
def fetch_accounting_futures_account_observation(**kwargs):
    return _accounting_source_call(fetch_futures_account_observation, **kwargs)


def fetch_accounting_spot_account_observation(**kwargs):
    return _accounting_source_call(fetch_spot_account_observation, **kwargs)


def fetch_accounting_futures_income_events(**kwargs):
    return _accounting_source_call(fetch_futures_income_events, **kwargs)


def fetch_accounting_futures_funding_rate_events(**kwargs):
    return _accounting_source_call(fetch_futures_funding_rate_events, **kwargs)


def fetch_accounting_spot_symbol_universe(**kwargs):
    return _accounting_source_call(fetch_spot_symbol_universe, **kwargs)


def fetch_accounting_spot_trade_events(**kwargs):
    return _accounting_source_call(fetch_spot_trade_events, **kwargs)


def fetch_accounting_deposit_events(**kwargs):
    return _accounting_source_call(fetch_deposit_events, **kwargs)


def fetch_accounting_withdrawal_events(**kwargs):
    return _accounting_source_call(fetch_withdrawal_events, **kwargs)


def fetch_accounting_internal_transfer_events(**kwargs):
    return _accounting_source_call(fetch_internal_transfer_events, **kwargs)


def fetch_open_positions(
    base_url: str,
    api_key: str | None = None,
    api_secret: str | None = None,
    timeout: float = 10.0,
) -> list[tuple[str, str]] | None:
    """Return venue-truth open positions as ``[(logical_symbol, direction), ...]``.

    Returns ``None`` on any error (credential miss, network failure, parse
    error, non-200 response). Callers interpret ``None`` as "venue truth
    unavailable" and must NOT close orphans in that case.

    ``direction`` is ``"long"`` for ``positionAmt > 0``, ``"short"`` for
    ``positionAmt < 0``. Zero-sized positions are filtered out.

    Symbols are normalized from Binance tickers to strategy-logical symbols
    (e.g. ``1000PEPEUSDT → PEPE``). One-way mode only — hedge-mode dual
    sides are handled via the sign of ``positionAmt``.
    """
    if api_key is None or api_secret is None:
        creds = load_credentials()
        if creds is None:
            log.info("[venue_binance] credentials missing — venue truth unavailable")
            return None
        api_key, api_secret = creds
    try:
        _, sign = _make_signer(api_secret)
    except Exception as exc:
        log.warning(f"[venue_binance] signer init failed: {exc}")
        return None
    try:
        acct = _signed_get(
            base_url, api_key, sign, "/fapi/v2/account", {}, timeout=timeout
        )
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] /fapi/v2/account failed: {exc}")
        return None
    except Exception as exc:
        log.warning(f"[venue_binance] /fapi/v2/account raised: {exc}")
        return None
    positions = acct.get("positions") if isinstance(acct, dict) else None
    if positions is None:
        log.warning("[venue_binance] response missing 'positions' key")
        return None
    out: list[tuple[str, str]] = []
    for p in positions:
        try:
            amt = float(p.get("positionAmt", 0) or 0)
        except (TypeError, ValueError):
            continue
        if amt == 0:
            continue
        direction = "long" if amt > 0 else "short"
        sym = _strip_usdt(p.get("symbol", ""))
        if sym:
            out.append((sym, direction))
    return out


def fetch_position_details(
    base_url: str | None = None,
    api_key: str | None = None,
    api_secret: str | None = None,
    account_type: str = "futures",
    timeout: float = 10.0,
) -> list[dict] | None:
    """Return full Binance venue-truth open positions for futures, spot, or dual accounts.

    Futures uses ``/fapi/v2/positionRisk`` because ``/fapi/v2/account`` does
    not expose all fields required for AL-P1-RECON-002 state repair. Spot uses
    ``/api/v3/account`` balances and deliberately reports ``entry_price=0``
    because Binance spot account state does not include entry basis. Quantity,
    prices, PnL, and leverage are returned as ``Decimal`` to avoid financial
    floats.

    Returns ``None`` on any credential, network, signing, or parse failure.
    Callers must treat ``None`` as "venue truth unavailable" and skip
    reconciliation mutations for that cycle.
    """
    if api_key is None or api_secret is None:
        creds = load_credentials()
        if creds is None:
            log.info(
                "[venue_binance] credentials missing — position details unavailable"
            )
            return None
        api_key, api_secret = creds
    try:
        _, sign = _make_signer(api_secret)
    except (RuntimeError, ValueError, TypeError) as exc:
        log.warning(f"[venue_binance] signer init failed: {exc}")
        return None
    account = _normalise_account_type(account_type)

    try:
        futures_positions: list[dict] | None = []
        spot_positions: list[dict] | None = []
        if account in {"futures", "dual"}:
            raw_positions = _signed_get(
                _default_base_url(base_url, "futures"),
                api_key,
                sign,
                "/fapi/v2/positionRisk",
                {},
                timeout=timeout,
            )
            if not isinstance(raw_positions, list):
                log.warning("[venue_binance] positionRisk response was not a list")
                return None
            futures_positions = _futures_position_details(raw_positions)
        if account in {"spot", "dual"}:
            raw_account = _signed_get(
                _default_base_url(base_url, "spot"),
                api_key,
                sign,
                "/api/v3/account",
                {},
                timeout=timeout,
            )
            if not isinstance(raw_account, dict):
                log.warning("[venue_binance] spot account response was not an object")
                return None
            spot_positions = _spot_position_details(raw_account)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] position detail fetch failed: {exc}")
        return None
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] position detail fetch raised: {exc}")
        return None
    if futures_positions is None or spot_positions is None:
        return None
    return list(futures_positions) + list(spot_positions)


def fetch_open_orders(
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    api_secret: str | None = None,
    account_type: str = "futures",
    timeout: float = 10.0,
) -> list[dict] | None:
    """Return currently open Binance orders for futures, spot, or dual accounts.

    USD-M Futures conditional orders are served by Binance's Algo Order API
    (``/fapi/v1/openAlgoOrders``). Include both regular and algo open orders so
    protective stops do not disappear from reconciliation after the migration.
    """
    if api_key is None or api_secret is None:
        creds = load_credentials()
        if creds is None:
            log.info("[venue_binance] credentials missing — open orders unavailable")
            return None
        api_key, api_secret = creds
    try:
        _, sign = _make_signer(api_secret)
    except (RuntimeError, ValueError, TypeError) as exc:
        log.warning(f"[venue_binance] signer init failed for open orders: {exc}")
        return None

    account = _normalise_account_type(account_type)
    out: list[dict] = []
    try:
        if account in {"futures", "dual"}:
            regular = _signed_get(
                _default_base_url(base_url, "futures"),
                api_key,
                sign,
                "/fapi/v1/openOrders",
                {},
                timeout=timeout,
            )
            if isinstance(regular, list):
                for row in regular:
                    if isinstance(row, dict):
                        item = dict(row)
                        item.setdefault("account_type", "futures")
                        item.setdefault("is_algo_order", False)
                        out.append(item)
            algo = _signed_get(
                _default_base_url(base_url, "futures"),
                api_key,
                sign,
                "/fapi/v1/openAlgoOrders",
                {},
                timeout=timeout,
            )
            if isinstance(algo, list):
                for row in algo:
                    if isinstance(row, dict):
                        item = dict(row)
                        item.setdefault("account_type", "futures")
                        item["is_algo_order"] = True
                        if item.get("clientAlgoId") and not item.get("clientOrderId"):
                            item["clientOrderId"] = item.get("clientAlgoId")
                        if item.get("algoId") and not item.get("orderId"):
                            item["orderId"] = item.get("algoId")
                        if item.get("triggerPrice") and not item.get("stopPrice"):
                            item["stopPrice"] = item.get("triggerPrice")
                        out.append(item)
        if account in {"spot", "dual"}:
            raw = _signed_get(
                _default_base_url(base_url, "spot"),
                api_key,
                sign,
                "/api/v3/openOrders",
                {},
                timeout=timeout,
            )
            if isinstance(raw, list):
                for row in raw:
                    if isinstance(row, dict):
                        item = dict(row)
                        item.setdefault("account_type", "spot")
                        out.append(item)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] open orders fetch failed: {exc}")
        return None
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] open orders parse failed: {exc}")
        return None
    return out


def cancel_open_order(
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    api_secret: str | None = None,
    symbol: str,
    order_id: str | int | None = None,
    orig_client_order_id: str | None = None,
    account_type: str = "futures",
    is_algo_order: bool = False,
    timeout: float = 10.0,
) -> dict | list | None:
    """Cancel a single open Binance order by venue or client order id."""
    if not symbol:
        raise ValueError("symbol is required")
    if order_id in (None, "") and not orig_client_order_id:
        raise ValueError("order_id or orig_client_order_id is required")
    if api_key is None or api_secret is None:
        creds = load_credentials()
        if creds is None:
            log.info("[venue_binance] credentials missing — cancel unavailable")
            return None
        api_key, api_secret = creds
    try:
        _, sign = _make_signer(api_secret)
    except (RuntimeError, ValueError, TypeError) as exc:
        log.warning(f"[venue_binance] signer init failed for cancel: {exc}")
        return None

    account = _normalise_account_type(account_type)
    host_account = "spot" if account == "spot" else "futures"
    path = "/api/v3/order" if host_account == "spot" else "/fapi/v1/order"
    if host_account == "futures" and is_algo_order:
        path = "/fapi/v1/algoOrder"
    params: dict[str, str] = {"symbol": str(symbol).upper()}
    if order_id not in (None, ""):
        params["algoId" if is_algo_order else "orderId"] = str(order_id)
    else:
        params["clientAlgoId" if is_algo_order else "origClientOrderId"] = str(
            orig_client_order_id
        )
    try:
        return _signed_delete(
            _default_base_url(base_url, host_account),
            api_key,
            sign,
            path,
            params,
            timeout=timeout,
        )
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] cancel order failed: {exc}")
        return None
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] cancel order parse failed: {exc}")
        return None


def fetch_recent_order_activity(
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    api_secret: str | None = None,
    account_type: str = "futures",
    lookback_minutes: int = 10,
    timeout: float = 10.0,
) -> dict[str, list[dict]] | None:
    """Fetch recent venue order/trade activity for reconciliation recovery.

    Returns a dict with:
      - ``open_orders``: currently open venue orders
      - ``trades``: recent fills/trades in ``lookback_minutes`` window

    On any credential/signing/network/parsing failure, returns ``None`` and
    callers should skip recovery mutations for that cycle.
    """
    if api_key is None or api_secret is None:
        creds = load_credentials()
        if creds is None:
            log.info(
                "[venue_binance] credentials missing — recent activity unavailable"
            )
            return None
        api_key, api_secret = creds

    try:
        _, sign = _make_signer(api_secret)
    except (RuntimeError, ValueError, TypeError) as exc:
        log.warning(f"[venue_binance] signer init failed for recent activity: {exc}")
        return None

    account = _normalise_account_type(account_type)
    start_ms = int((time.time() - max(1, int(lookback_minutes)) * 60) * 1000)

    try:
        open_orders: list[dict] = []
        trades: list[dict] = []
        symbols_for_trades: set[str] = set()

        if account in {"futures", "dual"}:
            raw_open = _signed_get(
                _default_base_url(base_url, "futures"),
                api_key,
                sign,
                "/fapi/v1/openOrders",
                {},
                timeout=timeout,
            )
            if isinstance(raw_open, list):
                futures_open = [row for row in raw_open if isinstance(row, dict)]
                open_orders.extend(futures_open)
                symbols_for_trades.update(
                    str(row.get("symbol") or "").upper()
                    for row in futures_open
                    if row.get("symbol")
                )
            for symbol in sorted(symbols_for_trades):
                try:
                    raw_trades = _signed_get(
                        _default_base_url(base_url, "futures"),
                        api_key,
                        sign,
                        "/fapi/v1/userTrades",
                        {"symbol": symbol, "startTime": start_ms, "limit": 1000},
                        timeout=timeout,
                    )
                except HTTPError as exc:
                    log.warning(
                        f"[venue_binance] futures userTrades({symbol}) failed: {exc}"
                    )
                    continue
                if isinstance(raw_trades, list):
                    trades.extend([row for row in raw_trades if isinstance(row, dict)])

        if account in {"spot", "dual"}:
            raw_open = _signed_get(
                _default_base_url(base_url, "spot"),
                api_key,
                sign,
                "/api/v3/openOrders",
                {},
                timeout=timeout,
            )
            spot_symbols: set[str] = set()
            if isinstance(raw_open, list):
                spot_open = [row for row in raw_open if isinstance(row, dict)]
                open_orders.extend(spot_open)
                spot_symbols.update(
                    str(row.get("symbol") or "").upper()
                    for row in spot_open
                    if row.get("symbol")
                )
            for symbol in sorted(spot_symbols):
                try:
                    raw_trades = _signed_get(
                        _default_base_url(base_url, "spot"),
                        api_key,
                        sign,
                        "/api/v3/myTrades",
                        {"symbol": symbol, "startTime": start_ms, "limit": 1000},
                        timeout=timeout,
                    )
                except HTTPError as exc:
                    log.warning(
                        f"[venue_binance] spot myTrades({symbol}) failed: {exc}"
                    )
                    continue
                if isinstance(raw_trades, list):
                    trades.extend([row for row in raw_trades if isinstance(row, dict)])
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] recent activity fetch failed: {exc}")
        return None
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] recent activity parse failed: {exc}")
        return None

    return {"open_orders": open_orders, "trades": trades}


def fetch_symbol_trade_history(
    *,
    symbols: list[str],
    base_url: str | None = None,
    api_key: str | None = None,
    api_secret: str | None = None,
    account_type: str = "spot",
    start_time_ms: int | None = None,
    end_time_ms: int | None = None,
    limit: int = 1000,
    timeout: float = 10.0,
) -> dict[str, list[dict]] | None:
    """Fetch signed per-symbol trade history for orphan reconciliation.

    Read-only helper for operator diagnostics and strategy-side reconciliation.
    It deliberately returns raw venue trade rows grouped by requested venue
    symbol (for example ``FILUSDT``), because the caller needs order IDs,
    sides, quantities, fees, and timestamps as evidence before mutating PG.
    Returns ``None`` on credential/signing/network failures.
    """
    if api_key is None or api_secret is None:
        creds = load_credentials()
        if creds is None:
            log.info("[venue_binance] credentials missing — symbol history unavailable")
            return None
        api_key, api_secret = creds

    try:
        _, sign = _make_signer(api_secret)
    except (RuntimeError, ValueError, TypeError) as exc:
        log.warning(f"[venue_binance] signer init failed for symbol history: {exc}")
        return None

    account = _normalise_account_type(account_type)
    path = "/fapi/v1/userTrades" if account == "futures" else "/api/v3/myTrades"
    host_account = "futures" if account == "futures" else "spot"
    host = _default_base_url(base_url, host_account)
    max_limit = max(1, min(int(limit or 1000), 1000))

    out: dict[str, list[dict]] = {}
    for raw_symbol in symbols:
        symbol = str(raw_symbol or "").upper().strip()
        if not symbol:
            continue
        if not symbol.endswith("USDT"):
            symbol = f"{symbol}USDT"
        params: dict[str, object] = {"symbol": symbol, "limit": max_limit}
        if start_time_ms is not None:
            params["startTime"] = int(start_time_ms)
        if end_time_ms is not None:
            params["endTime"] = int(end_time_ms)
        try:
            rows = _signed_get(host, api_key, sign, path, params, timeout=timeout)
        except HTTPError as exc:
            log.warning(f"[venue_binance] trade history {symbol} failed: {exc}")
            out[symbol] = []
            continue
        except (URLError, TimeoutError, OSError) as exc:
            log.warning(f"[venue_binance] trade history fetch failed: {exc}")
            return None
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            log.warning(f"[venue_binance] trade history parse failed: {exc}")
            return None
        out[symbol] = (
            [row for row in rows if isinstance(row, dict)]
            if isinstance(rows, list)
            else []
        )
    return out


def fetch_account_summary(
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    api_secret: str | None = None,
    account_type: str = "spot",
    timeout: float = 10.0,
) -> dict | None:
    """Fetch account-level capital truth from Binance.

    This is read-only telemetry for the UI. It returns normalized USDT capital
    fields used by the dashboard:
      - net_capital_usdt: wallet/cash plus marked open holdings
      - available_capital_usdt: immediately free USDT/available balance
      - blocked_capital_usdt: capital tied up in open holdings/margin/locks

    Spot values are computed from ``/api/v3/account`` plus public spot tickers.
    Futures values are read from ``/fapi/v2/account``.
    """
    if api_key is None or api_secret is None:
        creds = load_credentials()
        if creds is None:
            log.info(
                "[venue_binance] credentials missing — account summary unavailable"
            )
            return None
        api_key, api_secret = creds

    try:
        _, sign = _make_signer(api_secret)
    except (RuntimeError, ValueError, TypeError) as exc:
        log.warning(f"[venue_binance] signer init failed for account summary: {exc}")
        return None

    account = _normalise_account_type(account_type)

    try:
        if account == "futures":
            acct = _signed_get(
                _default_base_url(base_url, "futures"),
                api_key,
                sign,
                "/fapi/v2/account",
                {},
                timeout=timeout,
            )
            if not isinstance(acct, dict):
                return None
            margin_balance = _decimal_field(acct, "totalMarginBalance")
            wallet_balance = _decimal_field(acct, "totalWalletBalance")
            available = _decimal_field(acct, "availableBalance")
            initial_margin = _decimal_field(acct, "totalInitialMargin")
            unrealized = _decimal_field(acct, "totalUnrealizedProfit")
            net = margin_balance if margin_balance > 0 else wallet_balance + unrealized
            blocked = (
                initial_margin
                if initial_margin > 0
                else max(Decimal("0"), net - available)
            )
            return {
                "account_type": "futures",
                "source": "binance_fapi_v2_account",
                "currency": "USDT",
                "net_capital_usdt": float(net),
                "available_capital_usdt": float(available),
                "blocked_capital_usdt": float(blocked),
                "cash_usdt": float(wallet_balance),
                "position_value_usdt": float(blocked),
                "unrealized_pnl_usdt": float(unrealized),
                "as_of_ms": int(time.time() * 1000),
                "positions": [],
                "dust_positions": [],
            }

        spot_host = _default_base_url(base_url, "spot")
        acct = _signed_get(
            spot_host, api_key, sign, "/api/v3/account", {}, timeout=timeout
        )
        if not isinstance(acct, dict):
            return None

        # Collect only the USDT pairs we actually need to price held assets.
        # Passing `symbols=[...]` to /api/v3/ticker/price returns 1-2 rows
        # instead of the full 1400+ row ticker list.
        needed_symbols = sorted(
            {
                f"{str(b.get('asset', '')).upper()}USDT"
                for b in acct.get("balances", [])
                if isinstance(b, dict)
                and str(b.get("asset", "")).upper() not in ("USDT", "")
                and (_decimal_field(b, "free") + _decimal_field(b, "locked")) > 0
            }
        )
        if needed_symbols:
            # Binance demo's regex for `symbols` rejects whitespace
            # (`^\[("[A-Z0-9-_.]{1,20}"(,"[A-Z0-9-_.]{1,20}"){0,}){0,1}\]$` —
            # uppercase alnum plus `.-_`, 1-20 chars per symbol).
            # Default `json.dumps([...])` adds a space after each comma,
            # producing 400 -1100 on demo (live tolerates it). Compact
            # separators eliminate the space and match the regex exactly.
            raw_tickers = _public_get(
                spot_host,
                "/api/v3/ticker/price",
                {"symbols": json.dumps(needed_symbols, separators=(",", ":"))},
                timeout=timeout,
            )
        else:
            # No held non-stablecoin assets — skip the call entirely.
            # Passing `{}` would cause Binance to return the full 1400+ row
            # ticker list, wasting bandwidth and risking rate limits.
            raw_tickers = []
        tickers = {}
        if isinstance(raw_tickers, list):
            for row in raw_tickers:
                if isinstance(row, dict) and row.get("symbol"):
                    try:
                        tickers[str(row["symbol"]).upper()] = Decimal(
                            str(row.get("price", "0"))
                        )
                    except (InvalidOperation, ValueError):
                        continue

        cash_free = Decimal("0")
        cash_locked = Decimal("0")
        position_value = Decimal("0")
        positions: list[dict] = []
        dust_positions: list[dict] = []
        for row in acct.get("balances", []):
            if not isinstance(row, dict):
                continue
            asset = str(row.get("asset", "")).upper()
            if not asset:
                continue
            free = _decimal_field(row, "free")
            locked = _decimal_field(row, "locked")
            qty = free + locked
            if asset == "USDT":
                cash_free += free
                cash_locked += locked
                continue
            if qty == 0:
                continue
            price = tickers.get(f"{asset}USDT", Decimal("0"))
            value = qty * price if price > 0 else Decimal("0")
            position_value += value
            item = {
                "asset": asset,
                "quantity": float(qty),
                "free": float(free),
                "locked": float(locked),
                "price_usdt": float(price),
                "value_usdt": float(value),
                "is_dust": bool(value > 0 and value < Decimal("10")),
            }
            positions.append(item)
            if item["is_dust"]:
                dust_positions.append(item)

        net = cash_free + cash_locked + position_value
        blocked = cash_locked + position_value
        return {
            "account_type": "spot",
            "source": "binance_api_v3_account+ticker_price",
            "currency": "USDT",
            "net_capital_usdt": float(net),
            "available_capital_usdt": float(cash_free),
            "blocked_capital_usdt": float(blocked),
            "cash_usdt": float(cash_free + cash_locked),
            "position_value_usdt": float(position_value),
            "unrealized_pnl_usdt": 0.0,
            "as_of_ms": int(time.time() * 1000),
            "positions": positions,
            "dust_positions": dust_positions,
        }
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] account summary fetch failed: {exc}")
        return None
    except (json.JSONDecodeError, TypeError, ValueError, InvalidOperation) as exc:
        log.warning(f"[venue_binance] account summary parse failed: {exc}")
        return None
