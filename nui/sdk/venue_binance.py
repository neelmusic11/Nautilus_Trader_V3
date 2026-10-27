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
import hashlib
import hmac
import json
import logging
import os
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

try:
    from .accounting_types import (
        FuturesAccountObservation,
        FuturesIncomeEvent,
        SpotAccountObservation,
        SpotAssetBalance,
    )
except ImportError:  # pragma: no cover - direct SDK module import fallback
    from accounting_types import (
        FuturesAccountObservation,
        FuturesIncomeEvent,
        SpotAccountObservation,
        SpotAssetBalance,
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

# Binance documents income history as available only for the last three months.
# Ninety days is deliberately conservative across 90-, 91-, and 92-day spans.
_FUTURES_INCOME_HORIZON_MS = 90 * 24 * 60 * 60 * 1000

_SPOT_CASH_ASSETS = {
    "USDT",
    "USDC",
    "BUSD",
    "FDUSD",
    "TUSD",
    "DAI",
}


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
    if account == "spot":
        env_url = (
            os.environ.get("BINANCE_SPOT_BASE_URL", "").strip()
            or os.environ.get("BINANCE_BASE_URL", "").strip()
        )
        if env_url:
            return env_url
        mode = os.environ.get("STRATEGY_MODE", "").strip().lower()
        return LIVE_SPOT_BASE_URL if mode == "live" else DEMO_SPOT_BASE_URL
    env_url = (
        os.environ.get("BINANCE_FAPI_BASE_URL", "").strip()
        or os.environ.get("BINANCE_BASE_URL", "").strip()
    )
    if env_url:
        return env_url
    mode = os.environ.get("STRATEGY_MODE", "").strip().lower()
    return LIVE_BASE_URL if mode == "live" else DEMO_BASE_URL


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


def _canonical_payload_hash(payload: object) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def _strict_decimal(row: dict, key: str) -> Decimal:
    value = row[key]
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a JSON string")
    parsed = Decimal(value)
    if not parsed.is_finite():
        raise ValueError(f"{key} must be finite")
    return parsed


def _strict_int(row: dict, key: str) -> int:
    value = row[key]
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{key} must be a non-negative integer")
    return value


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
        account = _signed_get(
            host, api_key, sign, "/fapi/v2/account", {}, timeout=timeout
        )
        position_mode = _signed_get(
            host,
            api_key,
            sign,
            "/fapi/v1/positionSide/dual",
            {},
            timeout=timeout,
        )
        if not all(isinstance(payload, dict) for payload in (account, position_mode)):
            raise ValueError("futures account or mode response was not an object")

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
        }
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
        )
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
        account = _signed_get(
            _default_base_url(base_url, "spot"),
            api_key,
            sign,
            "/api/v3/account",
            {},
            timeout=timeout,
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

        return SpotAccountObservation(
            source="binance_api_v3_account",
            asset="USDT",
            usdt_free=_strict_decimal(usdt_rows[0], "free"),
            usdt_locked=_strict_decimal(usdt_rows[0], "locked"),
            inventory=tuple(inventory),
            source_event_time_ms=_strict_int(account, "updateTime"),
            fetched_at_ms=int(time.time() * 1000),
            raw_payload_hash=_canonical_payload_hash(account),
        )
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
    )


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
    rolling 90-day approximation of Binance's documented last-three-month horizon.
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
    if start_time_ms < now_ms - _FUTURES_INCOME_HORIZON_MS or end_time_ms > now_ms:
        log.warning(
            "[venue_binance] income bounds fall outside the conservative "
            "90-day retrievable horizon"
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

        while intervals:
            interval_start, interval_end = intervals.pop()
            rows = _signed_get(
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
                        raise ValueError("conflicting rows shared an income identity")
                    continue
                events_by_identity[event.venue_identity] = event
        return sorted(
            events_by_identity.values(),
            key=lambda event: (event.event_time_ms, event.venue_identity),
        )
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        log.warning(f"[venue_binance] income history fetch failed: {exc}")
        return None
    except (InvalidOperation, KeyError, RuntimeError, TypeError, ValueError) as exc:
        log.warning(f"[venue_binance] income history invalid: {exc}")
        return None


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
