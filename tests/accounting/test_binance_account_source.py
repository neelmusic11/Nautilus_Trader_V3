from dataclasses import FrozenInstanceError
from decimal import Decimal
from urllib.error import HTTPError

import pytest

from nui.sdk import venue_binance


def test_accounting_account_fingerprint_is_uid_bound_and_ignores_key_rotation():
    first = venue_binance.accounting_account_fingerprint(
        account_uid=123456789, account_namespace="deployment-a",
    )
    assert len(first) == 64
    assert "123456789" not in first
    assert first == venue_binance.accounting_account_fingerprint(
        account_uid=123456789, account_namespace="deployment-b",
    )
    assert venue_binance.accounting_account_fingerprint(
        account_uid=987654321, account_namespace="deployment-a",
    ) != first
    with pytest.raises(ValueError, match="account_uid"):
        venue_binance.accounting_account_fingerprint(account_uid=0)


def test_v1_account_fingerprint_upgrade_is_uid_bound_across_key_rotation():
    first = venue_binance.accounting_account_fingerprint_v1(
        account_uid=123456789, account_namespace="deployment-a",
    )
    assert first == venue_binance.accounting_account_fingerprint_v1(
        account_uid=123456789, account_namespace="deployment-b",
    )
    assert first != venue_binance.accounting_account_fingerprint_v1(
        account_uid=987654321, account_namespace="deployment-a",
    )


def test_accounting_account_fingerprint_binds_resolved_binance_environment():
    demo = venue_binance.AccountingBinanceRuntime(
        mode="demo",
        futures_base_url=venue_binance.DEMO_BASE_URL,
        spot_base_url=venue_binance.DEMO_SPOT_BASE_URL,
    )
    live = venue_binance.AccountingBinanceRuntime(
        mode="live",
        futures_base_url=venue_binance.LIVE_BASE_URL,
        spot_base_url=venue_binance.LIVE_SPOT_BASE_URL,
    )

    demo_fingerprint = venue_binance.accounting_account_fingerprint(
        account_uid=123456789, runtime=demo,
    )

    assert demo_fingerprint != venue_binance.accounting_account_fingerprint(
        account_uid=123456789, runtime=live,
    )
    assert venue_binance.accounting_binance_environment_identity(demo) == "demo"
    assert venue_binance.accounting_binance_environment_identity(live) == "live"


def test_custom_binance_environment_identity_normalizes_equivalent_urls():
    first = venue_binance.AccountingBinanceRuntime(
        mode="live",
        futures_base_url="HTTPS://Gateway.Example:443/binance/fapi/",
        spot_base_url="https://GATEWAY.example/binance/spot///",
    )
    second = venue_binance.AccountingBinanceRuntime(
        mode="live",
        futures_base_url="https://gateway.example/binance/fapi",
        spot_base_url="https://gateway.example:443/binance/spot",
    )

    assert (
        venue_binance.accounting_binance_environment_identity(first)
        == venue_binance.accounting_binance_environment_identity(second)
        == (
            "custom:live:https://gateway.example/binance/fapi|"
            "https://gateway.example/binance/spot"
        )
    )
    assert venue_binance.accounting_account_fingerprint(
        account_uid=123456789, runtime=first,
    ) == venue_binance.accounting_account_fingerprint(
        account_uid=123456789, runtime=second,
    )


@pytest.fixture
def futures_account_payload() -> dict:
    return {
        "multiAssetsMargin": False,
        "totalWalletBalance": "999999.99999999",
        "totalMarginBalance": "123.4567890123456789",
        "totalUnrealizedProfit": "-0.0000000000000001",
        "availableBalance": "100.0000000000000000",
        "updateTime": 0,
        "assets": [
            {"asset": "BTC", "walletBalance": "4.2", "updateTime": 1_771_000_000_000},
            {
                "asset": "USDT",
                "walletBalance": "123.4567890123456788",
                "updateTime": 1_772_000_000_123,
            },
        ],
    }


def _install_signed_responses(monkeypatch, responses):
    calls = []

    def fake_signed_get(base_url, api_key, sign, path, params, timeout):
        calls.append((base_url, api_key, path, params, timeout))
        response = responses[path]
        if isinstance(response, BaseException):
            raise response
        return response

    monkeypatch.setattr(venue_binance, "_signed_get", fake_signed_get)
    return calls


def test_futures_observation_uses_exact_usdt_asset_and_proves_modes(
    monkeypatch, futures_account_payload
):
    calls = _install_signed_responses(
        monkeypatch,
        {
            "/fapi/v2/account": futures_account_payload,
            "/fapi/v1/positionSide/dual": {"dualSidePosition": False},
        },
    )
    monkeypatch.setattr(venue_binance.time, "time", lambda: 1_772_000_001.987)

    observation = venue_binance.fetch_futures_account_observation(
        base_url="https://fixture.invalid",
        api_key="fixture-key",
        api_secret="fixture-secret",
        timeout=3.5,
    )

    assert observation is not None
    assert observation.source == "binance_fapi_v2_account"
    assert observation.asset == "USDT"
    assert observation.wallet_balance == Decimal("123.4567890123456788")
    assert observation.wallet_balance != Decimal(
        futures_account_payload["totalWalletBalance"]
    )
    assert observation.total_margin_balance == Decimal("123.4567890123456789")
    assert observation.total_unrealized_profit == Decimal("-0.0000000000000001")
    assert observation.available_balance == Decimal("100.0000000000000000")
    assert observation.account_mode == "single_asset"
    assert observation.position_mode == "one_way"
    assert observation.single_asset_eligible is True
    assert observation.source_event_time_ms == 1_772_000_000_123
    assert "USDT assets[].updateTime" in (observation.__class__.__doc__ or "")
    assert observation.fetched_at_ms == 1_772_000_001_987
    assert len(observation.raw_payload_hash) == 64
    assert all(
        isinstance(value, Decimal)
        for value in (
            observation.wallet_balance,
            observation.total_margin_balance,
            observation.total_unrealized_profit,
            observation.available_balance,
        )
    )
    assert [call[2] for call in calls] == [
        "/fapi/v2/account",
        "/fapi/v1/positionSide/dual",
    ]
    assert all(call[3] == {} for call in calls)
    with pytest.raises(FrozenInstanceError):
        observation.wallet_balance = Decimal("0")


def test_futures_observation_reports_multi_asset_and_hedge_mode(
    monkeypatch, futures_account_payload
):
    futures_account_payload["multiAssetsMargin"] = True
    _install_signed_responses(
        monkeypatch,
        {
            "/fapi/v2/account": futures_account_payload,
            "/fapi/v1/positionSide/dual": {"dualSidePosition": True},
        },
    )

    observation = venue_binance.fetch_futures_account_observation(
        api_key="key", api_secret="secret"
    )

    assert observation is not None
    assert observation.account_mode == "multi_assets"
    assert observation.position_mode == "hedge"
    assert observation.single_asset_eligible is False


@pytest.mark.parametrize(
    ("mutate", "position_payload"),
    [
        (
            lambda account: account.update(assets=[]),
            {"dualSidePosition": False},
        ),
        (
            lambda account: account["assets"][1].pop("walletBalance"),
            {"dualSidePosition": False},
        ),
        (
            lambda account: account["assets"][1].pop("updateTime"),
            {"dualSidePosition": False},
        ),
        (
            lambda account: account.pop("multiAssetsMargin"),
            {"dualSidePosition": False},
        ),
        (
            lambda account: account.update(multiAssetsMargin="false"),
            {"dualSidePosition": False},
        ),
        (
            lambda account: None,
            {},
        ),
        (
            lambda account: None,
            {"dualSidePosition": "false"},
        ),
    ],
)
def test_futures_observation_rejects_missing_usdt_or_invalid_mode_evidence(
    monkeypatch, futures_account_payload, mutate, position_payload
):
    mutate(futures_account_payload)
    _install_signed_responses(
        monkeypatch,
        {
            "/fapi/v2/account": futures_account_payload,
            "/fapi/v1/positionSide/dual": position_payload,
        },
    )

    assert (
        venue_binance.fetch_futures_account_observation(
            api_key="key", api_secret="secret"
        )
        is None
    )


def test_futures_observation_preserves_legitimate_zero(
    monkeypatch, futures_account_payload
):
    futures_account_payload["assets"][1]["walletBalance"] = "0"
    futures_account_payload["totalMarginBalance"] = "0.000"
    futures_account_payload["totalUnrealizedProfit"] = "0"
    futures_account_payload["availableBalance"] = "0.00"
    _install_signed_responses(
        monkeypatch,
        {
            "/fapi/v2/account": futures_account_payload,
            "/fapi/v1/positionSide/dual": {"dualSidePosition": False},
        },
    )

    observation = venue_binance.fetch_futures_account_observation(
        api_key="key", api_secret="secret"
    )

    assert observation is not None
    assert observation.wallet_balance == Decimal("0")
    assert observation.total_margin_balance == Decimal("0.000")
    assert observation.total_unrealized_profit == Decimal("0")
    assert observation.available_balance == Decimal("0.00")


@pytest.mark.parametrize(
    "error",
    [
        TimeoutError("fixture timeout"),
        HTTPError("https://fixture.invalid", 429, "rate limited", {}, None),
    ],
)
def test_futures_observation_returns_none_on_timeout_or_rate_limit(monkeypatch, error):
    _install_signed_responses(monkeypatch, {"/fapi/v2/account": error})

    assert (
        venue_binance.fetch_futures_account_observation(
            api_key="key", api_secret="secret"
        )
        is None
    )


@pytest.fixture
def spot_account_payload() -> dict:
    return {
        "uid": 123456789,
        "updateTime": 1_772_100_000_456,
        "balances": [
            {
                "asset": "USDT",
                "free": "10.0000000000000001",
                "locked": "2.5000000000000002",
            },
            {
                "asset": "BTC",
                "free": "0.001234567890123456",
                "locked": "0.000000000000000001",
            },
            {"asset": "ETH", "free": "0", "locked": "0.00"},
        ],
    }


def test_spot_observation_keeps_usdt_cash_separate_from_raw_inventory(
    monkeypatch, spot_account_payload
):
    calls = _install_signed_responses(
        monkeypatch, {"/api/v3/account": spot_account_payload}
    )
    monkeypatch.setattr(venue_binance.time, "time", lambda: 1_772_100_001.001)

    observation = venue_binance.fetch_spot_account_observation(
        base_url="https://spot-fixture.invalid",
        api_key="fixture-key",
        api_secret="fixture-secret",
    )

    assert observation is not None
    assert observation.account_uid == 123456789
    assert observation.source == "binance_api_v3_account"
    assert observation.asset == "USDT"
    assert observation.usdt_free == Decimal("10.0000000000000001")
    assert observation.usdt_locked == Decimal("2.5000000000000002")
    assert observation.total_usdt_cash == Decimal("12.5000000000000003")
    assert not hasattr(observation, "deployable_cash")
    assert observation.source_event_time_ms == 1_772_100_000_456
    assert observation.fetched_at_ms == 1_772_100_001_001
    assert [(row.asset, row.free, row.locked) for row in observation.inventory] == [
        ("BTC", Decimal("0.001234567890123456"), Decimal("0.000000000000000001")),
        ("ETH", Decimal("0"), Decimal("0.00")),
    ]
    assert calls[0][2:] == ("/api/v3/account", {}, 10.0)
    with pytest.raises(FrozenInstanceError):
        observation.inventory[0].free = Decimal("0")


@pytest.mark.parametrize(
    "payload",
    [
        {"updateTime": 123, "balances": []},
        {"updateTime": 123, "balances": [{"asset": "USDT", "free": "1"}]},
        {
            "updateTime": 123,
            "balances": [{"asset": "USDT", "free": "bad", "locked": "0"}],
        },
        {
            "uid": 0,
            "updateTime": 123,
            "balances": [{"asset": "USDT", "free": "1", "locked": "0"}],
        },
        {"balances": [{"asset": "USDT", "free": "1", "locked": "0"}]},
    ],
)
def test_spot_observation_rejects_malformed_or_missing_usdt(monkeypatch, payload):
    _install_signed_responses(monkeypatch, {"/api/v3/account": payload})

    assert (
        venue_binance.fetch_spot_account_observation(api_key="key", api_secret="secret")
        is None
    )
