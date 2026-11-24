from __future__ import annotations

from decimal import Decimal
from email.message import Message
from io import BytesIO
from urllib.error import HTTPError

import pytest

from nui.sdk import venue_binance


NOW_MS = 2_000_000_000_000


@pytest.fixture(autouse=True)
def _fixed_clock(monkeypatch):
    monkeypatch.setattr(venue_binance.time, "time", lambda: NOW_MS / 1000)


def test_spot_trade_history_is_bounded_paginated_exact_and_account_scoped(monkeypatch):
    calls = []
    rows = [
        {
            "symbol": "BTCUSDT", "id": 7, "orderId": 70,
            "price": "60000.00000001", "qty": "0.00100000000001",
            "quoteQty": "60.0000000106000001", "commission": "0.000001",
            "commissionAsset": "BTC", "time": NOW_MS - 5_000,
            "isBuyer": True, "isMaker": False, "isBestMatch": True,
        },
        {
            "symbol": "BTCUSDT", "id": 8, "orderId": 71,
            "price": "61000", "qty": "0.002", "quoteQty": "122",
            "commission": "0.122", "commissionAsset": "USDT",
            "time": NOW_MS - 4_000, "isBuyer": False,
            "isMaker": True, "isBestMatch": True,
        },
    ]

    def fake_get(base_url, api_key, sign, path, params, timeout):
        calls.append((path, dict(params)))
        if len(calls) == 1:
            return rows[:1]
        if len(calls) == 2:
            return rows[1:]
        return []

    monkeypatch.setattr(venue_binance, "_signed_get", fake_get)
    events = venue_binance.fetch_spot_trade_events(
        account_namespace="demo-primary", symbol="BTCUSDT",
        base_asset="BTC", quote_asset="USDT",
        start_time_ms=NOW_MS - 10_000, end_time_ms=NOW_MS,
        api_key="key", api_secret="secret", limit=1,
    )

    assert events is not None
    assert [event.trade_id for event in events] == ["7", "8"]
    assert events[0].quantity == Decimal("0.00100000000001")
    assert events[0].quote_quantity == Decimal("60.0000000106000001")
    assert events[0].venue_identity == "binance_spot_trade:demo-primary:BTCUSDT:7"
    assert all(event.account_namespace == "demo-primary" for event in events)
    assert calls
    assert all("fromId" not in params for _, params in calls)
    assert all(
        params["endTime"] - params["startTime"] <= 86_400_000
        for _, params in calls
    )


def test_signed_transport_preserves_429_retry_after(monkeypatch):
    headers = Message()
    headers["Retry-After"] = "17"
    error = HTTPError(
        "https://spot.test/api/v3/myTrades", 429, "rate limited",
        headers, BytesIO(b'{"code":-1003}'),
    )
    monkeypatch.setattr(venue_binance, "urlopen", lambda *_a, **_k: (_ for _ in ()).throw(error))

    with pytest.raises(venue_binance.BinanceRateLimitError) as raised:
        venue_binance.fetch_accounting_spot_account_observation(
            base_url="https://spot.test", api_key="key", api_secret="secret",
        )
    assert raised.value.retry_after_seconds == 17


def test_existing_sdk_method_keeps_fail_closed_none_on_429(monkeypatch):
    headers = Message()
    headers["Retry-After"] = "23"
    error = HTTPError(
        "https://futures.test/fapi/v2/positionRisk", 429, "rate limited",
        headers, BytesIO(b'{"code":-1003}'),
    )
    monkeypatch.setattr(
        venue_binance, "urlopen",
        lambda *_a, **_k: (_ for _ in ()).throw(error),
    )
    assert venue_binance.fetch_open_positions(
        "https://futures.test", "key", "secret",
    ) is None


def test_spot_symbol_universe_uses_existing_transport_and_preserves_status_and_quote(monkeypatch):
    calls = []
    monkeypatch.setattr(
        venue_binance, "_public_get",
        lambda base, path, params, timeout: calls.append(
            (base, path, params, timeout)
        ) or {"symbols": [
            {"symbol": "BTCUSDT", "baseAsset": "BTC", "quoteAsset": "USDT", "status": "TRADING"},
            {"symbol": "ETHBTC", "baseAsset": "ETH", "quoteAsset": "BTC", "status": "TRADING"},
            {"symbol": "OLDUSDT", "baseAsset": "OLD", "quoteAsset": "USDT", "status": "BREAK"},
        ]},
    )
    assert venue_binance.fetch_spot_symbol_universe(base_url="https://spot.test") == (
        ("BTCUSDT", "BTC", "USDT", "TRADING"),
        ("ETHBTC", "ETH", "BTC", "TRADING"),
        ("OLDUSDT", "OLD", "USDT", "BREAK"),
    )
    assert calls == [("https://spot.test", "/api/v3/exchangeInfo", {}, 10.0)]


@pytest.mark.parametrize(
    "changes",
    [
        {"symbol": ""},
        {"start_time_ms": NOW_MS - 86_400_000 - 1},
        {"end_time_ms": NOW_MS + 1},
        {"limit": 1001},
    ],
)
def test_spot_trade_history_rejects_invalid_bounds_before_signed_read(monkeypatch, changes):
    calls = []
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *a, **k: calls.append(a))
    kwargs = dict(
        account_namespace="demo-primary", symbol="BTCUSDT",
        base_asset="BTC", quote_asset="USDT",
        start_time_ms=NOW_MS - 1_000, end_time_ms=NOW_MS,
        api_key="key", api_secret="secret", limit=1000,
    )
    kwargs.update(changes)
    assert venue_binance.fetch_spot_trade_events(**kwargs) is None
    assert calls == []


def test_spot_trade_duplicate_is_deduped_and_conflict_fails_closed(monkeypatch):
    row = {
        "symbol": "ETHUSDT", "id": 4, "orderId": 40, "price": "2",
        "qty": "3", "quoteQty": "6", "commission": "0",
        "commissionAsset": "ETH", "time": NOW_MS - 1,
        "isBuyer": True, "isMaker": False, "isBestMatch": True,
    }
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *a, **k: [row, row])
    kwargs = dict(
        account_namespace="acct", symbol="ETHUSDT", base_asset="ETH",
        quote_asset="USDT", start_time_ms=NOW_MS - 100,
        end_time_ms=NOW_MS, api_key="key", api_secret="secret", limit=3,
    )
    assert len(venue_binance.fetch_spot_trade_events(**kwargs)) == 1
    conflict = dict(row, quoteQty="7")
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *a, **k: [row, conflict])
    assert venue_binance.fetch_spot_trade_events(**kwargs) is None


def test_spot_trade_rejects_negative_unsigned_values(monkeypatch):
    row = {
        "symbol": "ETHUSDT", "id": 4, "orderId": 40, "price": "2",
        "qty": "-3", "quoteQty": "6", "commission": "0",
        "commissionAsset": "ETH", "time": NOW_MS - 1,
        "isBuyer": True, "isMaker": False, "isBestMatch": True,
    }
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *a, **k: [row])
    assert venue_binance.fetch_spot_trade_events(
        account_namespace="acct", symbol="ETHUSDT", base_asset="ETH",
        quote_asset="USDT", start_time_ms=NOW_MS - 100,
        end_time_ms=NOW_MS, api_key="key", api_secret="secret",
    ) is None


def test_third_asset_fee_requires_exact_timestamped_quote_valuation(monkeypatch):
    row = {
        "symbol": "BTCUSDT", "id": 9, "orderId": 90, "price": "60000",
        "qty": "0.001", "quoteQty": "60", "commission": "0.01",
        "commissionAsset": "BNB", "time": NOW_MS - 1,
        "isBuyer": True, "isMaker": False, "isBestMatch": True,
    }
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *a, **k: [row])
    monkeypatch.setattr(venue_binance, "_public_get", lambda *a, **k: [])
    kwargs = dict(
        account_namespace="acct", symbol="BTCUSDT", base_asset="BTC",
        quote_asset="USDT", start_time_ms=NOW_MS - 10,
        end_time_ms=NOW_MS, api_key="key", api_secret="secret",
    )
    unresolved = venue_binance.fetch_spot_trade_events(**kwargs)
    assert unresolved is not None and len(unresolved) == 1
    assert unresolved[0].commission_quote_value is None

    calls = []
    monkeypatch.setattr(
        venue_binance, "_public_get",
        lambda base, path, params, timeout: calls.append((path, params)) or [
            {"a": 1, "p": "300", "q": "2", "f": 1, "l": 1,
             "T": NOW_MS - 1, "m": False, "M": True},
        ],
    )
    events = venue_binance.fetch_spot_trade_events(**kwargs)
    assert events is not None
    assert events[0].commission_quote_value == Decimal("3.00")
    assert events[0].commission_valuation_time_ms == NOW_MS - 1
    assert len(events[0].commission_valuation_hash) == 64
    assert calls == [("/api/v3/aggTrades", {
        "symbol": "BNBUSDT", "startTime": NOW_MS - 1,
        "endTime": NOW_MS - 1, "limit": 1000,
    })]


def test_non_usdt_quote_trade_is_retained_and_exactly_valued_when_available(monkeypatch):
    row = {
        "symbol": "ETHBTC", "id": 12, "orderId": 120, "price": "0.05",
        "qty": "2", "quoteQty": "0.1", "commission": "0",
        "commissionAsset": "ETH", "time": NOW_MS - 1,
        "isBuyer": True, "isMaker": False, "isBestMatch": True,
    }
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *a, **k: [row])
    kwargs = dict(
        account_namespace="acct", symbol="ETHBTC", base_asset="ETH",
        quote_asset="BTC", start_time_ms=NOW_MS - 10,
        end_time_ms=NOW_MS, api_key="key", api_secret="secret",
    )
    monkeypatch.setattr(venue_binance, "_public_get", lambda *a, **k: [])
    unresolved = venue_binance.fetch_spot_trade_events(**kwargs)
    assert unresolved is not None and len(unresolved) == 1
    assert unresolved[0].quote_usdt_value is None
    raw_hash = unresolved[0].raw_payload_hash

    calls = []
    monkeypatch.setattr(
        venue_binance, "_public_get",
        lambda base, path, params, timeout: calls.append((path, params)) or [{
            "a": 1, "p": "60000", "q": "0.2", "f": 1, "l": 1,
            "T": NOW_MS - 1, "m": False, "M": True,
        }],
    )
    valued = venue_binance.fetch_spot_trade_events(**kwargs)
    assert valued is not None and valued[0].quote_usdt_value == Decimal("6000.0")
    assert valued[0].raw_payload_hash == raw_hash
    assert valued[0].quote_valuation_time_ms == NOW_MS - 1
    assert len(valued[0].quote_valuation_hash) == 64
    assert valued[0].quote_valuation_payload == ({
        "a": 1, "p": "60000", "q": "0.2", "f": 1, "l": 1,
        "T": NOW_MS - 1, "m": False, "M": True,
    },)
    assert calls == [("/api/v3/aggTrades", {
        "symbol": "BTCUSDT", "startTime": NOW_MS - 1,
        "endTime": NOW_MS - 1, "limit": 1000,
    })]


@pytest.mark.parametrize(
    ("function_name", "path", "id_field", "expected_type", "expected_amount"),
    [
        ("fetch_deposit_events", "/sapi/v1/capital/deposit/hisrec", "id", "DEPOSIT", Decimal("1.25")),
        ("fetch_withdrawal_events", "/sapi/v1/capital/withdraw/history", "id", "WITHDRAWAL", Decimal("-1.25")),
    ],
)
def test_deposit_withdrawal_offset_pagination_and_sign(
    monkeypatch, function_name, path, id_field, expected_type, expected_amount
):
    calls = []
    row = {
        id_field: "stable-id", "txId": "chain-tx", "coin": "USDT",
        "amount": "1.25", "insertTime": NOW_MS - 1_000, "status": 1,
        "network": "ETH", "address": "fixture",
    }
    if expected_type == "WITHDRAWAL":
        row.pop("insertTime")
        row["applyTime"] = "2033-05-18 03:33:19"
        row["status"] = 6
        row["transactionFee"] = "0.005000000000000001"

    def fake_get(base_url, api_key, sign, request_path, params, timeout):
        calls.append((request_path, dict(params)))
        return [row] if params["offset"] == 0 else []

    monkeypatch.setattr(venue_binance, "_signed_get", fake_get)
    events = getattr(venue_binance, function_name)(
        account_namespace="demo-primary", start_time_ms=NOW_MS - 5_000,
        end_time_ms=NOW_MS, api_key="key", api_secret="secret", limit=1,
    )
    assert events is not None and len(events) == 1
    assert events[0].event_type == expected_type
    if expected_type == "WITHDRAWAL":
        assert events[0].principal_amount == Decimal("1.25")
        assert events[0].transaction_fee == Decimal("0.005000000000000001")
        assert events[0].amount == Decimal("-1.255000000000000001")
    else:
        assert events[0].amount == expected_amount
    assert events[0].is_settled is True
    assert events[0].venue_identity.endswith(":demo-primary:stable-id")
    assert calls == [
        (path, {"startTime": NOW_MS - 5_000, "endTime": NOW_MS, "offset": 0, "limit": 1}),
        (path, {"startTime": NOW_MS - 5_000, "endTime": NOW_MS, "offset": 1, "limit": 1}),
    ]


def test_cash_history_rejects_ninety_day_or_unbounded_window(monkeypatch):
    calls = []
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *a, **k: calls.append(a))
    for function in (venue_binance.fetch_deposit_events, venue_binance.fetch_withdrawal_events):
        assert function(
            account_namespace="acct", start_time_ms=NOW_MS - 90 * 86_400_000,
            end_time_ms=NOW_MS, api_key="key", api_secret="secret",
        ) is None
    assert calls == []


def test_cash_history_allows_old_requested_history_when_each_page_span_is_below_ninety_days(monkeypatch):
    calls = []
    monkeypatch.setattr(
        venue_binance, "_signed_get",
        lambda *args, **_kwargs: calls.append(args) or [],
    )
    old_start = NOW_MS - 400 * 86_400_000
    assert venue_binance.fetch_deposit_events(
        account_namespace="acct", start_time_ms=old_start,
        end_time_ms=old_start + 10 * 86_400_000,
        api_key="key", api_secret="secret",
    ) == []
    assert len(calls) == 1


def test_cash_and_transfer_horizons_use_calendar_months_not_day_approximations(monkeypatch):
    calls = []
    def fake_get(*args, **_kwargs):
        calls.append(args)
        return {"total": 0, "rows": []} if args[3] == "/sapi/v1/asset/transfer" else []
    monkeypatch.setattr(venue_binance, "_signed_get", fake_get)
    three_months = venue_binance._subtract_calendar_months_ms(NOW_MS, 3)
    six_months = venue_binance._subtract_calendar_months_ms(NOW_MS, 6)
    assert venue_binance.fetch_deposit_events(
        account_namespace="acct", start_time_ms=three_months,
        end_time_ms=NOW_MS, api_key="key", api_secret="secret",
    ) == []
    assert venue_binance.fetch_internal_transfer_events(
        account_namespace="acct", transfer_type="MAIN_UMFUTURE",
        start_time_ms=six_months, end_time_ms=NOW_MS,
        api_key="key", api_secret="secret",
    ) == []
    assert len(calls) == 2


def test_unsettled_cashflow_is_evidence_but_cannot_be_posted(monkeypatch):
    row = {
        "id": "pending", "txId": "tx", "coin": "USDT", "amount": "2",
        "insertTime": NOW_MS - 1, "status": 0,
    }
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *a, **k: [row])
    events = venue_binance.fetch_deposit_events(
        account_namespace="acct", start_time_ms=NOW_MS - 100,
        end_time_ms=NOW_MS, api_key="key", api_secret="secret",
    )
    assert events is not None and events[0].is_settled is False


def test_cashflow_rejects_negative_unsigned_venue_amount(monkeypatch):
    row = {
        "id": "bad", "coin": "USDT", "amount": "-2",
        "insertTime": NOW_MS - 1, "status": 1,
    }
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *a, **k: [row])
    assert venue_binance.fetch_deposit_events(
        account_namespace="acct", start_time_ms=NOW_MS - 100,
        end_time_ms=NOW_MS, api_key="key", api_secret="secret",
    ) is None


def test_internal_transfer_requires_type_uses_one_based_pages_and_six_month_horizon(monkeypatch):
    calls = []
    row = {
        "asset": "USDT", "amount": "3.5", "type": "MAIN_UMFUTURE",
        "tranId": 99, "timestamp": NOW_MS - 10, "status": "CONFIRMED",
    }

    def fake_get(base_url, api_key, sign, path, params, timeout):
        calls.append((path, dict(params)))
        return {"total": 1, "rows": [row]} if params["current"] == 1 else {"total": 1, "rows": []}

    monkeypatch.setattr(venue_binance, "_signed_get", fake_get)
    events = venue_binance.fetch_internal_transfer_events(
        account_namespace="acct", transfer_type="MAIN_UMFUTURE",
        start_time_ms=NOW_MS - 1_000, end_time_ms=NOW_MS,
        api_key="key", api_secret="secret", size=1,
    )
    assert events is not None and events[0].event_type == "POOL_TRANSFER"
    assert events[0].transfer_type == "MAIN_UMFUTURE"
    assert events[0].amount == Decimal("-3.5")
    assert events[0].principal_amount == Decimal("3.5")
    assert events[0].raw_payload_hash == venue_binance._canonical_payload_hash(row)
    assert calls == [
        ("/sapi/v1/asset/transfer", {
            "type": "MAIN_UMFUTURE", "startTime": NOW_MS - 1_000,
            "endTime": NOW_MS, "current": 1, "size": 1,
        })
    ]
    calls.clear()
    assert venue_binance.fetch_internal_transfer_events(
        account_namespace="acct", transfer_type="", start_time_ms=NOW_MS - 1,
        end_time_ms=NOW_MS, api_key="key", api_secret="secret",
    ) is None
    assert venue_binance.fetch_internal_transfer_events(
        account_namespace="acct", transfer_type="MAIN_UMFUTURE",
        start_time_ms=NOW_MS - 183 * 86_400_000, end_time_ms=NOW_MS,
        api_key="key", api_secret="secret",
    ) is None
    assert calls == []


def test_only_confirmed_internal_transfer_is_settled(monkeypatch):
    def fetch(status):
        row = {
            "asset": "USDT", "amount": "1", "type": "MAIN_UMFUTURE",
            "tranId": 7, "timestamp": NOW_MS - 1, "status": status,
        }
        monkeypatch.setattr(
            venue_binance, "_signed_get",
            lambda *a, **k: {"total": 1, "rows": [row]},
        )
        return venue_binance.fetch_internal_transfer_events(
            account_namespace="acct", transfer_type="MAIN_UMFUTURE",
            start_time_ms=NOW_MS - 10, end_time_ms=NOW_MS,
            api_key="key", api_secret="secret",
        )[0]

    assert fetch("CONFIRMED").is_settled is True
    assert fetch("PENDING").is_pending is True
    assert fetch("FAILED").is_settled is False
    assert fetch("FAILED").is_pending is False


def test_confirmed_inbound_spot_transfer_keeps_positive_pool_relative_amount(monkeypatch):
    row = {
        "asset": "USDT", "amount": "5", "type": "UMFUTURE_MAIN",
        "tranId": 8, "timestamp": NOW_MS - 1, "status": "CONFIRMED",
    }
    monkeypatch.setattr(
        venue_binance, "_signed_get",
        lambda *a, **k: {"total": 1, "rows": [row]},
    )
    event = venue_binance.fetch_internal_transfer_events(
        account_namespace="acct", transfer_type="UMFUTURE_MAIN",
        start_time_ms=NOW_MS - 10, end_time_ms=NOW_MS,
        api_key="key", api_secret="secret",
    )[0]
    assert event.amount == Decimal("5")
    assert event.principal_amount == Decimal("5")
