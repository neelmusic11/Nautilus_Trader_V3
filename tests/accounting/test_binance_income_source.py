import hashlib
import json
from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError

import pytest

from nui.sdk import venue_binance


CAPTURED_CONFLICT = (
    Path(__file__).resolve().parents[2]
    / "docs/sys_docs/_forensics/accounting/nui-pnl-misattribution"
    / "2026-11-08-binance-income-identity/sanitized-conflicting-pair.json"
)


@pytest.fixture(autouse=True)
def _fixed_clock(monkeypatch):
    monkeypatch.setattr(venue_binance.time, "time", lambda: 10.0)


def _income(
    tran_id: int,
    event_time_ms: int,
    income_type: str,
    amount: str,
    *,
    asset: str = "USDT",
    symbol: str = "BTCUSDT",
    trade_id: str | int = "",
) -> dict:
    return {
        "symbol": symbol,
        "incomeType": income_type,
        "income": amount,
        "asset": asset,
        "info": income_type,
        "time": event_time_ms,
        "tranId": tran_id,
        "tradeId": trade_id,
    }


def _canonical_hash(payload: dict) -> str:
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def _install_bounded_history(monkeypatch, history: list[dict]):
    calls = []

    def fake_signed_get(base_url, api_key, sign, path, params, timeout):
        calls.append((path, dict(params), timeout))
        rows = [
            row
            for row in history
            if params["startTime"] <= row["time"] <= params["endTime"]
        ]
        return rows[: params["limit"]]

    monkeypatch.setattr(venue_binance, "_signed_get", fake_signed_get)
    return calls


def test_income_bisects_full_intervals_without_obsolete_page_and_preserves_fields(
    monkeypatch,
):
    history = [
        _income(11, 1_000, "REALIZED_PNL", "12.34567890123456789"),
        _income(12, 2_000, "FUNDING_FEE", "-0.00000000000000001"),
        _income(13, 3_000, "COMMISSION", "-1.25"),
        _income(14, 4_000, "TRANSFER", "0", asset="BNB", symbol=""),
    ]
    calls = _install_bounded_history(monkeypatch, history)
    monkeypatch.setattr(venue_binance.time, "time", lambda: 10.321)

    events = venue_binance.fetch_futures_income_events(
        account_namespace="demo-primary",
        base_url="https://fixture.invalid",
        api_key="fixture-key",
        api_secret="fixture-secret",
        start_time_ms=1_000,
        end_time_ms=4_000,
        limit=2,
        timeout=4.0,
    )

    assert events is not None
    assert [event.income_type for event in events] == [
        "REALIZED_PNL",
        "FUNDING_FEE",
        "COMMISSION",
        "TRANSFER",
    ]
    assert events[0].account_namespace == "demo-primary"
    assert events[0].amount == Decimal("12.34567890123456789")
    assert events[1].amount == Decimal("-0.00000000000000001")
    assert events[3].amount == Decimal("0")
    assert events[3].asset == "BNB"
    assert events[0].symbol == "BTCUSDT"
    assert events[3].symbol is None
    assert events[0].venue_transaction_id == "11"
    assert events[0].venue_trade_id is None
    assert (
        events[0].venue_identity
        == "binance_futures_income:demo-primary:REALIZED_PNL:11"
    )
    assert events[0].event_time_ms == 1_000
    assert events[0].fetched_at_ms == 10_321
    assert events[0].raw_payload_hash == _canonical_hash(history[0])
    assert all(isinstance(event.amount, Decimal) for event in events)
    assert calls == [
        ("/fapi/v1/income", {"startTime": 1_000, "endTime": 4_000, "limit": 2}, 4.0),
        ("/fapi/v1/income", {"startTime": 1_000, "endTime": 2_500, "limit": 2}, 4.0),
        ("/fapi/v1/income", {"startTime": 1_000, "endTime": 1_750, "limit": 2}, 4.0),
        ("/fapi/v1/income", {"startTime": 1_751, "endTime": 2_500, "limit": 2}, 4.0),
        ("/fapi/v1/income", {"startTime": 2_501, "endTime": 4_000, "limit": 2}, 4.0),
        ("/fapi/v1/income", {"startTime": 2_501, "endTime": 3_250, "limit": 2}, 4.0),
        ("/fapi/v1/income", {"startTime": 3_251, "endTime": 4_000, "limit": 2}, 4.0),
    ]
    assert all("page" not in params for _, params, _ in calls)
    with pytest.raises(FrozenInstanceError):
        events[0].amount = Decimal("0")


def test_income_preserves_optional_exact_trade_identity(monkeypatch):
    row = _income(21, 1_000, "REALIZED_PNL", "1.25", trade_id="9007199254740993")
    _install_bounded_history(monkeypatch, [row])
    events = venue_binance.fetch_futures_income_events(
        account_namespace="demo-primary", base_url="https://fixture.invalid",
        api_key="fixture-key", api_secret="fixture-secret",
        start_time_ms=1_000, end_time_ms=1_000, limit=2,
    )
    assert events is not None
    assert events[0].venue_trade_id == "9007199254740993"


def test_public_funding_rate_history_preserves_exact_rate_and_sends_no_credentials(
    monkeypatch,
):
    row = {
        "symbol": "BTCUSDT", "fundingTime": 1_800_000_000_000,
        "fundingRate": "-0.000012345678901234",
        "markPrice": "60000.0",
    }
    calls = []

    def fake_public_get(base_url, path, params, timeout):
        calls.append((base_url, path, params, timeout))
        return [row]

    monkeypatch.setattr(venue_binance, "_public_get", fake_public_get)
    events = venue_binance.fetch_futures_funding_rate_events(
        symbol="BTCUSDT", start_time_ms=1_800_000_000_000,
        end_time_ms=1_800_000_000_000,
        base_url="https://fixture.invalid", timeout=4.0,
    )
    assert events is not None
    assert events[0].funding_rate == Decimal("-0.000012345678901234")
    assert events[0].venue_identity == (
        "binance_futures_funding_rate:BTCUSDT:1800000000000"
    )
    assert events[0].raw_payload_hash == _canonical_hash(row)
    assert calls == [(
        "https://fixture.invalid", "/fapi/v1/fundingRate",
        {
            "symbol": "BTCUSDT", "startTime": 1_800_000_000_000,
            "endTime": 1_800_000_000_000, "limit": 1000,
        }, 4.0,
    )]
    assert not ({"apiKey", "signature", "timestamp", "recvWindow"} & calls[0][2].keys())


def test_public_funding_rate_history_fails_closed_on_wrong_time(monkeypatch):
    monkeypatch.setattr(venue_binance, "_public_get", lambda *args, **kwargs: [{
        "symbol": "BTCUSDT", "fundingTime": 1_800_000_000_001,
        "fundingRate": "0.0001",
    }])
    assert venue_binance.fetch_futures_funding_rate_events(
        symbol="BTCUSDT", start_time_ms=1_800_000_000_000,
        end_time_ms=1_800_000_000_000,
        base_url="https://fixture.invalid",
    ) is None


def test_overlapping_income_windows_keep_account_scoped_identity_and_hash(monkeypatch):
    row = _income(21, 1_000, "TRANSFER", "1")
    reordered = dict(reversed(list(row.items())))
    pages = iter([[row], [reordered]])

    monkeypatch.setattr(
        venue_binance, "_signed_get", lambda *args, **kwargs: next(pages)
    )
    one = venue_binance.fetch_futures_income_events(
        account_namespace="demo-primary",
        api_key="key",
        api_secret="secret",
        start_time_ms=1,
        end_time_ms=2_000,
        limit=100,
    )
    two = venue_binance.fetch_futures_income_events(
        account_namespace="demo-primary",
        api_key="key",
        api_secret="secret",
        start_time_ms=500,
        end_time_ms=2_500,
        limit=100,
    )

    assert one is not None and two is not None
    assert one[0].venue_identity == two[0].venue_identity
    assert one[0].raw_payload_hash == two[0].raw_payload_hash


def test_same_transaction_in_two_namespaces_has_distinct_identity(monkeypatch):
    row = _income(21, 1_000, "TRANSFER", "1")
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *args, **kwargs: [row])

    one = venue_binance.fetch_futures_income_events(
        account_namespace="demo-primary",
        api_key="key",
        api_secret="secret",
        start_time_ms=1,
        end_time_ms=2_000,
    )
    two = venue_binance.fetch_futures_income_events(
        account_namespace="live-primary",
        api_key="key",
        api_secret="secret",
        start_time_ms=1,
        end_time_ms=2_000,
    )

    assert one is not None and two is not None
    assert one[0].venue_identity != two[0].venue_identity


@pytest.mark.parametrize(
    "namespace", ["", " ", "UPPER", "has space", "bad:colon", "a" * 129]
)
def test_income_rejects_invalid_account_namespace_without_a_signed_call(
    monkeypatch, namespace
):
    calls = []
    monkeypatch.setattr(
        venue_binance, "_signed_get", lambda *args, **kwargs: calls.append(args)
    )

    assert (
        venue_binance.fetch_futures_income_events(
            account_namespace=namespace,
            api_key="key",
            api_secret="secret",
            start_time_ms=1,
            end_time_ms=2,
        )
        is None
    )
    assert calls == []


def test_exact_duplicate_income_rows_are_deduplicated(monkeypatch):
    row = _income(31, 1_000, "REALIZED_PNL", "1")
    monkeypatch.setattr(
        venue_binance, "_signed_get", lambda *args, **kwargs: [row, row]
    )

    events = venue_binance.fetch_futures_income_events(
        account_namespace="demo-primary",
        api_key="key",
        api_secret="secret",
        start_time_ms=1_000,
        end_time_ms=2_000,
        limit=3,
    )

    assert events is not None
    assert [event.venue_transaction_id for event in events] == ["31"]


def test_conflicting_rows_with_same_scoped_identity_fail_closed(monkeypatch):
    first = _income(31, 1_000, "REALIZED_PNL", "1")
    conflict = _income(31, 1_000, "REALIZED_PNL", "2")
    monkeypatch.setattr(
        venue_binance, "_signed_get", lambda *args, **kwargs: [first, conflict]
    )

    assert (
        venue_binance.fetch_futures_income_events(
            account_namespace="demo-primary",
            api_key="key",
            api_secret="secret",
            start_time_ms=1_000,
            end_time_ms=2_000,
            limit=3,
        )
        is None
    )


def test_captured_conflict_fails_closed_with_field_names_only(monkeypatch, caplog):
    fixture_bytes = CAPTURED_CONFLICT.read_bytes()
    assert hashlib.sha256(fixture_bytes).hexdigest() == (
        "fb02f3cf4a9f3340495f77fd5d2443ebfde18f202bcb4557f50559d78e621417"
    )
    fixture = json.loads(fixture_bytes)
    assert fixture["identity"] == {
        "account_namespace": "ntv3-demo-primary",
        "incomeType": "TRANSFER",
        "tranId": "0",
    }
    assert fixture["differing_fields"] == ["income", "time"]
    assert [row["raw_payload_hash"] for row in fixture["rows"]] == [
        "d78e326020303080b59a542e20d0d97ff1ef5379fc816d6a91f7e5277ad61654",
        "79dd9aa756f703664299f9c73c5ad5a32d49f1451f141de002bc8a2ecd0461e2",
    ]
    rows = [row["payload"] for row in fixture["rows"]]
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *args, **kwargs: rows)
    monkeypatch.setattr(
        venue_binance.time, "time", lambda: (max(row["time"] for row in rows) + 1) / 1000
    )

    with caplog.at_level("WARNING"):
        events = venue_binance.fetch_futures_income_events(
            account_namespace="ntv3-demo-primary",
            api_key="fixture-key-must-not-appear",
            api_secret="fixture-secret-must-not-appear",
            start_time_ms=min(row["time"] for row in rows),
            end_time_ms=max(row["time"] for row in rows),
            limit=1000,
        )

    assert events is None
    assert caplog.messages == [
        "[venue_binance] income history invalid: conflicting rows shared an income "
        'identity; differing_fields=["income","time"]'
    ]
    forbidden = {
        "37.14755508",
        "0.01000000",
        "1793242629000",
        "1793242633000",
        "fixture-key-must-not-appear",
        "fixture-secret-must-not-appear",
        fixture["rows"][0]["raw_payload_hash"],
        fixture["rows"][1]["raw_payload_hash"],
    }
    assert all(value not in caplog.text for value in forbidden)


def test_conflict_diagnostic_json_escapes_external_field_names(monkeypatch, caplog):
    first = _income(31, 1_000, "REALIZED_PNL", "1")
    conflict = dict(first)
    hostile_field = 'forged\nwarning "quoted"'
    first[hostile_field] = "first-value-must-not-appear"
    conflict[hostile_field] = "second-value-must-not-appear"
    monkeypatch.setattr(
        venue_binance, "_signed_get", lambda *args, **kwargs: [first, conflict]
    )

    with caplog.at_level("WARNING"):
        events = venue_binance.fetch_futures_income_events(
            account_namespace="demo-primary",
            api_key="key",
            api_secret="secret",
            start_time_ms=1_000,
            end_time_ms=2_000,
            limit=3,
        )

    assert events is None
    assert caplog.messages == [
        "[venue_binance] income history invalid: conflicting rows shared an income "
        'identity; differing_fields=["forged\\nwarning \\"quoted\\""]'
    ]
    assert hostile_field not in caplog.text
    assert "first-value-must-not-appear" not in caplog.text
    assert "second-value-must-not-appear" not in caplog.text


@pytest.mark.parametrize(
    ("first_change", "second_change", "expected_fields"),
    [
        ({"info": {"kind": 1}}, {"info": {"kind": 1.0}}, ["info"]),
        ({}, {"futureResponseField": False}, ["futureResponseField"]),
    ],
)
def test_conflict_diagnostic_compares_canonical_json_fields(
    monkeypatch, caplog, first_change, second_change, expected_fields
):
    first = _income(31, 1_000, "REALIZED_PNL", "1") | first_change
    conflict = _income(31, 1_000, "REALIZED_PNL", "1") | second_change
    monkeypatch.setattr(
        venue_binance, "_signed_get", lambda *args, **kwargs: [first, conflict]
    )

    with caplog.at_level("WARNING"):
        events = venue_binance.fetch_futures_income_events(
            account_namespace="demo-primary",
            api_key="key",
            api_secret="secret",
            start_time_ms=1_000,
            end_time_ms=2_000,
            limit=3,
        )

    assert events is None
    encoded_fields = json.dumps(expected_fields, separators=(",", ":"))
    assert caplog.messages == [
        "[venue_binance] income history invalid: conflicting rows shared an income "
        f"identity; differing_fields={encoded_fields}"
    ]
    assert '"kind"' not in caplog.text


def test_full_single_millisecond_interval_fails_closed(monkeypatch):
    page = [
        _income(31, 1_000, "REALIZED_PNL", "1"),
        _income(32, 1_000, "COMMISSION", "-0.1"),
    ]
    calls = []

    def fake_signed_get(base_url, api_key, sign, path, params, timeout):
        calls.append(dict(params))
        return page

    monkeypatch.setattr(venue_binance, "_signed_get", fake_signed_get)

    assert (
        venue_binance.fetch_futures_income_events(
            account_namespace="demo-primary",
            api_key="key",
            api_secret="secret",
            start_time_ms=1_000,
            end_time_ms=1_000,
            limit=2,
        )
        is None
    )
    assert calls == [{"startTime": 1_000, "endTime": 1_000, "limit": 2}]


def test_income_empty_interval_exhausts_with_unchanged_bounds(monkeypatch):
    calls = []

    def fake_signed_get(base_url, api_key, sign, path, params, timeout):
        calls.append(dict(params))
        return []

    monkeypatch.setattr(venue_binance, "_signed_get", fake_signed_get)

    events = venue_binance.fetch_futures_income_events(
        account_namespace="demo-primary",
        api_key="key",
        api_secret="secret",
        start_time_ms=5_000,
        end_time_ms=5_100,
        limit=1_000,
    )

    assert events == []
    assert calls == [{"startTime": 5_000, "endTime": 5_100, "limit": 1_000}]


@pytest.mark.parametrize("limit", [True, False, 0, -1, 1_001, 2.0, "2", None])
def test_income_rejects_invalid_limit_without_coercion_or_signed_call(
    monkeypatch, limit
):
    calls = []
    monkeypatch.setattr(
        venue_binance, "_signed_get", lambda *args, **kwargs: calls.append(args)
    )

    assert (
        venue_binance.fetch_futures_income_events(
            account_namespace="demo-primary",
            api_key="key",
            api_secret="secret",
            start_time_ms=1,
            end_time_ms=2,
            limit=limit,
        )
        is None
    )
    assert calls == []


@pytest.mark.parametrize(
    ("start_time_ms", "end_time_ms"),
    [
        (int(datetime(2033, 7, 30, tzinfo=timezone.utc).timestamp() * 1000),
         int(datetime(2033, 10, 31, tzinfo=timezone.utc).timestamp() * 1000)),
        (int(datetime(2033, 10, 31, tzinfo=timezone.utc).timestamp() * 1000) - 1_000,
         int(datetime(2033, 10, 31, tzinfo=timezone.utc).timestamp() * 1000) + 1),
    ],
)
def test_income_rejects_unretrievable_or_future_bounds_without_signed_call(
    monkeypatch, start_time_ms, end_time_ms
):
    calls = []
    now_ms = int(datetime(2033, 10, 31, tzinfo=timezone.utc).timestamp() * 1000)
    monkeypatch.setattr(venue_binance.time, "time", lambda: now_ms / 1000)
    monkeypatch.setattr(
        venue_binance, "_signed_get", lambda *args, **kwargs: calls.append(args)
    )

    assert (
        venue_binance.fetch_futures_income_events(
            account_namespace="demo-primary",
            api_key="key",
            api_secret="secret",
            start_time_ms=start_time_ms,
            end_time_ms=end_time_ms,
        )
        is None
    )
    assert calls == []


def test_income_accepts_exact_three_calendar_month_horizon(monkeypatch):
    now_ms = int(datetime(2033, 10, 31, tzinfo=timezone.utc).timestamp() * 1000)
    start_ms = int(datetime(2033, 7, 31, tzinfo=timezone.utc).timestamp() * 1000)
    calls = []
    monkeypatch.setattr(venue_binance.time, "time", lambda: now_ms / 1000)

    def fake_signed_get(base_url, api_key, sign, path, params, timeout):
        calls.append(dict(params))
        return []

    monkeypatch.setattr(venue_binance, "_signed_get", fake_signed_get)

    assert (
        venue_binance.fetch_futures_income_events(
            account_namespace="demo-primary",
            api_key="key",
            api_secret="secret",
            start_time_ms=start_ms,
            end_time_ms=now_ms,
        )
        == []
    )
    assert calls == [
        {
            "startTime": start_ms,
            "endTime": now_ms,
            "limit": 1_000,
        }
    ]


@pytest.mark.parametrize(
    "error",
    [
        TimeoutError("fixture timeout"),
        HTTPError("https://fixture.invalid", 429, "rate limited", {}, None),
    ],
)
def test_income_returns_none_not_partial_results_on_transport_failure(
    monkeypatch, error
):
    root = [
        _income(41, 1_000, "REALIZED_PNL", "1"),
        _income(42, 2_000, "COMMISSION", "-1"),
    ]
    responses = iter([root, error])

    def fake_signed_get(base_url, api_key, sign, path, params, timeout):
        response = next(responses)
        if isinstance(response, BaseException):
            raise response
        return response

    monkeypatch.setattr(venue_binance, "_signed_get", fake_signed_get)

    assert (
        venue_binance.fetch_futures_income_events(
            account_namespace="demo-primary",
            api_key="key",
            api_secret="secret",
            start_time_ms=1_000,
            end_time_ms=9_000,
            limit=2,
        )
        is None
    )


@pytest.mark.parametrize(
    "bad_page",
    [
        {"not": "a list"},
        [_income(51, 1_000, "REALIZED_PNL", "not-a-decimal")],
        [{"incomeType": "REALIZED_PNL", "income": "1", "asset": "USDT", "time": 1_000}],
        [_income(51, 999, "REALIZED_PNL", "1")],
    ],
)
def test_income_rejects_malformed_or_out_of_interval_pages(monkeypatch, bad_page):
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *args, **kwargs: bad_page)

    assert (
        venue_binance.fetch_futures_income_events(
            account_namespace="demo-primary",
            api_key="key",
            api_secret="secret",
            start_time_ms=1_000,
            end_time_ms=2_000,
        )
        is None
    )


@pytest.mark.parametrize("tran_id", ["51", -1, True])
def test_income_rejects_noncanonical_transaction_identity(monkeypatch, tran_id):
    row = _income(51, 1_000, "REALIZED_PNL", "1")
    row["tranId"] = tran_id
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *args, **kwargs: [row])

    assert (
        venue_binance.fetch_futures_income_events(
            account_namespace="demo-primary",
            api_key="key",
            api_secret="secret",
            start_time_ms=1_000,
            end_time_ms=2_000,
        )
        is None
    )


@pytest.mark.parametrize("income_type", ["REALIZED:PNL", "realized_pnl", ""])
def test_income_rejects_ambiguous_income_type_identity(monkeypatch, income_type):
    row = _income(51, 1_000, income_type, "1")
    monkeypatch.setattr(venue_binance, "_signed_get", lambda *args, **kwargs: [row])

    assert (
        venue_binance.fetch_futures_income_events(
            account_namespace="demo-primary",
            api_key="key",
            api_secret="secret",
            start_time_ms=1_000,
            end_time_ms=2_000,
        )
        is None
    )


@pytest.mark.parametrize("start,end", [(2_000, 1_000), (-1, 1_000)])
def test_income_rejects_invalid_caller_bounds(start, end):
    with pytest.raises(ValueError):
        venue_binance.fetch_futures_income_events(
            account_namespace="demo-primary",
            api_key="key",
            api_secret="secret",
            start_time_ms=start,
            end_time_ms=end,
        )
