from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
from uuid import UUID

import pytest
import yaml
from fastapi import HTTPException
from pydantic import ValidationError

from nui.sdk.accounting_types import FuturesAccountObservation, SpotAccountObservation
from nui.sdk.accounting_types import SpotAssetBalance
from nui.sdk.venue_binance import (
    accounting_account_fingerprint,
)


POOL_ID = "11111111-1111-4111-8111-111111111111"
PREVIEW_ID = "22222222-2222-4222-8222-222222222222"
ACCOUNT_UID_A = 123456789
ACCOUNT_UID_B = 987654321
ACCOUNT_FINGERPRINT_A = accounting_account_fingerprint(account_uid=ACCOUNT_UID_A)
BINANCE_ENVIRONMENT = "demo"
SPOT_COVERAGE_WATERMARK = datetime(2026, 10, 27, 23, 59, tzinfo=timezone.utc)
RESET_TARGETS = [
    {"strategy_id": "S3", "target_realized_wallet": "30.000"},
    {"strategy_id": "S8", "target_realized_wallet": "20.000"},
]
RESET_CAPITAL_VERSION = 1
RESET_CAPITAL_HASH = hashlib.sha256(json.dumps(
    {"capital_version": RESET_CAPITAL_VERSION, "targets": RESET_TARGETS},
    sort_keys=True, separators=(",", ":"),
).encode()).hexdigest()


def _allocation_config():
    return {"targets": RESET_TARGETS}


def _reset_execution(**kwargs):
    from nui.manager.accounting_admin import ResetExecution

    kwargs.setdefault("reason", "operator reset")
    kwargs.setdefault(
        "targets",
        tuple(
            (row["strategy_id"], row["target_realized_wallet"])
            for row in RESET_TARGETS
        ),
    )
    return ResetExecution(**kwargs)


def _futures_observation(
    *, wallet: str = "421.123456789012345678", fetched_at_ms=2_000_000,
    raw_payload_hash: str | None = None,
):
    return FuturesAccountObservation(
        source="binance_fapi_v2_account",
        asset="USDT",
        wallet_balance=Decimal(wallet),
        total_margin_balance=Decimal(wallet),
        total_unrealized_profit=Decimal("0"),
        available_balance=Decimal(wallet),
        account_mode="single_asset",
        position_mode="hedge",
        single_asset_eligible=True,
        source_event_time_ms=fetched_at_ms - 100,
        fetched_at_ms=fetched_at_ms,
        raw_payload_hash=raw_payload_hash or f"account-{wallet}",
    )


def _spot_observation(
    *, fetched_at_ms=2_000_000, source_event_time_ms=1_999_900,
    account_uid=ACCOUNT_UID_A, usdt_free="99.125", raw_payload_hash="spot-account",
):
    return SpotAccountObservation(
        account_uid=account_uid,
        source="binance_api_v3_account",
        asset="USDT",
        usdt_free=Decimal(usdt_free),
        usdt_locked=Decimal("0.875"),
        inventory=(
            SpotAssetBalance(asset="BTC", free=Decimal("0.01"), locked=Decimal("0.002")),
            SpotAssetBalance(
                asset="ETH", free=Decimal("0.00000000"), locked=Decimal("0.00000000"),
            ),
        ),
        source_event_time_ms=source_event_time_ms,
        fetched_at_ms=fetched_at_ms,
        raw_payload_hash=raw_payload_hash,
    )


class FakeTransport:
    def __init__(self, *, pool_kind="FUTURES", coverage_watermarks=None):
        self.pool_kind = pool_kind
        self.calls = []
        self.consume_result = True
        self.coverage_watermarks = list(
            coverage_watermarks or [SPOT_COVERAGE_WATERMARK]
        )

    def read_pool(self, pool_id):
        self.calls.append(("read_pool", pool_id))
        return {
            "pool_id": pool_id,
            "pool_key": "binance-futures-usdt" if self.pool_kind == "FUTURES" else "binance-spot-usdt",
            "pool_kind": self.pool_kind,
            "asset": "USDT",
            "account_mode": "SINGLE_ASSET" if self.pool_kind == "FUTURES" else "CASH",
            "position_mode": "HEDGE" if self.pool_kind == "FUTURES" else None,
            "account_fingerprint": ACCOUNT_FINGERPRINT_A,
        }

    def read_spot_universe_coverage(self, pool_id, symbols):
        self.calls.append(("read_spot_universe_coverage", pool_id, tuple(symbols)))
        if len(self.coverage_watermarks) > 1:
            return self.coverage_watermarks.pop(0)
        return self.coverage_watermarks[0]

    def create_fixed_preview(self, **kwargs):
        self.calls.append(("create_fixed_preview", kwargs))
        return PREVIEW_ID

    def consume_preview(self, **kwargs):
        self.calls.append(("consume_preview", kwargs))
        return self.consume_result

    def fail_preview(self, **kwargs):
        self.calls.append(("fail_preview", kwargs))
        return True

    def activate_fixed_reset(self, **kwargs):
        self.calls.append(("activate_fixed_reset", kwargs))
        return {
            "preview_id": PREVIEW_ID,
            "epoch_id": "33333333-3333-4333-8333-333333333333",
            "reconciliation_id": "44444444-4444-4444-8444-444444444444",
            "state": "ACTIVE",
            "entry_authorization_enabled": False,
            "allocation_basis": "FIXED_AMOUNT",
            "capital_version": 1,
            "capital_hash": RESET_CAPITAL_HASH,
        }

    def read_reconciliation(self, pool_id):
        self.calls.append(("read_reconciliation", pool_id))
        return {
            "pool_id": pool_id,
            "epoch_id": "33333333-3333-4333-8333-333333333333",
            "status": "HEALTHY",
            "entry_authorization_enabled": False,
            "expected_amount": "421.123456789012345678",
            "observed_amount": "421.123456789012345678",
            "difference": "0",
            "source_fresh_at": "2026-10-28T00:00:00+00:00",
        }


def _service(
    transport, *, observations=None, identity_observations=None,
    positions=None, orders=None, clock=None, symbol_universes=None,
    spot_coverage_symbols=None, allow_demo_uncovered_spot_reset=False,
):
    from nui.manager.accounting_admin import AccountingAdminService

    observations = iter(observations or [_futures_observation()] * 4)
    identities = iter(identity_observations or [_spot_observation()] * 4)
    positions = iter(positions or [[]] * 4)
    orders = iter(orders or [[]] * 4)
    symbol_universes = iter(symbol_universes or [(
        ("BTCUSDT", "BTC", "USDT", "TRADING"),
        ("ETHUSDT", "ETH", "USDT", "BREAK"),
    )] * 4)
    return AccountingAdminService(
        transport=transport,
        fetch_futures_account=lambda: next(observations),
        fetch_spot_account=(
            (lambda: next(observations)) if transport.pool_kind == "SPOT"
            else (lambda: next(identities))
        ),
        fetch_positions=lambda **_kwargs: next(positions),
        fetch_open_orders=lambda **_kwargs: next(orders),
        fetch_spot_symbol_universe=lambda: next(symbol_universes),
        spot_coverage_symbols=spot_coverage_symbols,
        allow_demo_uncovered_spot_reset=allow_demo_uncovered_spot_reset,
        account_fingerprint=accounting_account_fingerprint,
        clock=clock or (lambda: datetime.fromtimestamp(2_000, tz=timezone.utc)),
        token_factory=lambda: "server-preview-token",
        preview_ttl=timedelta(minutes=5),
    )


def test_head_reset_contract_is_fixed_amount_only():
    from nui.manager.routers import accounting as router_module

    body = router_module.ResetPreviewBody(
        reason="fixed opening",
        targets=[
            {"strategy_id": "S3", "target_realized_wallet": "100.000"},
            {"strategy_id": "S8", "target_realized_wallet": "50.000"},
        ],
    )
    assert [row.model_dump() for row in body.targets] == [
        {"strategy_id": "S3", "target_realized_wallet": "100.000"},
        {"strategy_id": "S8", "target_realized_wallet": "50.000"},
    ]
    with pytest.raises(ValidationError):
        router_module.ResetPreviewBody(
            reason="legacy percentage is not head authority",
            allocation_version=1,
            allocation_config_hash="a" * 64,
            allocations=[{"strategy_id": "S3", "allocation_pct": "100"}],
        )

    root = Path(__file__).resolve().parents[2]
    router_source = (root / "nui/manager/routers/accounting.py").read_text()
    admin_source = (root / "nui/manager/accounting_admin.py").read_text()
    assert "allocation_pct" not in router_source
    assert "SELECT public.create_fixed_accounting_reset_preview" in admin_source
    assert "SELECT public.activate_fixed_accounting_reset" in admin_source
    assert "SELECT public.activate_accounting_reset" not in admin_source


def test_spot_preview_response_preserves_bounded_unicode_venue_assets():
    from nui.manager.routers import accounting as router_module

    balance = router_module.SignedBalanceEvidence(
        asset="币安人生", free="1", locked="0", total="1",
    )
    market = router_module.SymbolMarketEvidence(
        symbol="UNICODEUSDT", base_asset="牛来", quote_asset="USDT",
        status="TRADING",
    )

    assert balance.asset == "币安人生"
    assert market.base_asset == "牛来"
    with pytest.raises(ValidationError):
        router_module.SignedBalanceEvidence(
            asset="", free="1", locked="0", total="1",
        )
    with pytest.raises(ValidationError):
        router_module.SymbolMarketEvidence(
            symbol="UNICODEUSDT", base_asset="牛" * 33,
            quote_asset="USDT", status="TRADING",
        )


def test_preview_requires_fresh_signed_flat_and_orderless_proof():
    from nui.manager.accounting_admin import AccountingConflict, AccountingUnavailable

    for positions, orders, error in (
        (None, [], AccountingUnavailable),
        ([], None, AccountingUnavailable),
        ([{"symbol": "BTCUSDT", "quantity": Decimal("0.01")}], [], AccountingConflict),
        ([], [{"symbol": "BTCUSDT", "orderId": 7}], AccountingConflict),
    ):
        transport = FakeTransport()
        service = _service(transport, positions=[positions], orders=[orders])
        with pytest.raises(error):
            service.preview_reset(
                pool_id=POOL_ID, actor="admin", reason="operator reset",
                **_allocation_config(),
            )
        assert not any(call[0] == "create_fixed_preview" for call in transport.calls)


def test_preview_returns_exact_binance_baseline_and_persists_only_hashes_and_expiry():
    transport = FakeTransport()
    response = _service(transport).preview_reset(
        pool_id=POOL_ID, actor="admin", reason="new accounting era",
        **_allocation_config(),
    )

    assert response["preview_id"] == PREVIEW_ID
    assert response["preview_token"] == "server-preview-token"
    assert response["pool_id"] == POOL_ID
    assert response["mode"] == "FUTURES_SINGLE_ASSET_HEDGE"
    assert response["baseline"]["asset"] == "USDT"
    assert response["baseline"]["amount"] == "421.123456789012345678"
    assert response["opening_house"] == [
        {
            "account_key": "HOUSE/RESERVE", "asset": "USDT",
            "amount": "371.123456789012345678",
            "cost_basis": {
                "status": "KNOWN", "amount": "371.123456789012345678",
                "source": "SIGNED_CASH",
            },
        },
    ]
    from nui.manager.routers.accounting import ResetPreviewResponse
    ResetPreviewResponse.model_validate(response)
    assert response["inventory"] == []
    assert response["preconditions"] == {"fresh": True, "flat": True, "orderless": True}
    create = next(call[1] for call in transport.calls if call[0] == "create_fixed_preview")
    assert create["operator_identity"] == "admin"
    assert create["preview_token_hash"] != response["preview_token"]
    assert len(create["preview_token_hash"]) == 64
    assert create["payload_hash"] == response["payload_hash"]
    assert create["source_hash"] == response["source_hash"]
    assert response["credential_fingerprint"] == ACCOUNT_FINGERPRINT_A
    assert response["account_uid"] == ACCOUNT_UID_A
    assert response["capital_version"] == RESET_CAPITAL_VERSION
    assert response["capital_hash"] == RESET_CAPITAL_HASH
    assert response["targets"] == RESET_TARGETS
    assert create["audit_payload"]["capital_hash"] == RESET_CAPITAL_HASH
    assert create["audit_payload"]["targets"] == RESET_TARGETS
    assert create["expires_at"] == datetime.fromtimestamp(2_000, tz=timezone.utc) + timedelta(minutes=5)
    assert set(create) == {
        "pool_id", "payload_hash", "source_hash", "operator_identity",
        "preview_token_hash", "expires_at", "audit_payload",
    }


def test_preview_uses_exact_fixed_targets_and_rejects_overallocation():
    targets = [
        {"strategy_id": "S3", "target_realized_wallet": "0.001"},
        {"strategy_id": "S8", "target_realized_wallet": "0.003"},
    ]
    transport = FakeTransport()
    response = _service(
        transport,
        observations=[_futures_observation(wallet="0.142857142857142858")],
    ).preview_reset(
        pool_id=POOL_ID, actor="admin", reason="exact fixed targets", targets=targets,
    )

    assert response["opening_house"] == [
        {
            "account_key": "HOUSE/RESERVE", "asset": "USDT",
            "amount": "0.138857142857142858",
            "cost_basis": {
                "status": "KNOWN", "amount": "0.138857142857142858",
                "source": "SIGNED_CASH",
            },
        },
    ]
    from nui.manager.accounting_admin import AccountingConflict

    with pytest.raises(AccountingConflict, match="exceeds"):
        _service(
            FakeTransport(), observations=[_futures_observation(wallet="49.999")],
        ).preview_reset(
            pool_id=POOL_ID, actor="admin", reason="over target",
            **_allocation_config(),
        )


def test_spot_preview_uses_free_plus_locked_and_books_inventory_to_house():
    transport = FakeTransport(pool_kind="SPOT")
    response = _service(
        transport,
        observations=[_spot_observation()],
    ).preview_reset(
        pool_id=POOL_ID, actor="admin", reason="spot reset", **_allocation_config(),
    )
    assert response["mode"] == "SPOT_CASH"
    assert response["baseline"]["amount"] == "100.000"
    assert response["inventory"] == [{"asset": "BTC", "amount": "0.012"}]
    assert response["signed_balances"] == [
        {"asset": "USDT", "free": "99.125", "locked": "0.875", "total": "100.000"},
        {"asset": "BTC", "free": "0.01", "locked": "0.002", "total": "0.012"},
        {
            "asset": "ETH", "free": "0.00000000", "locked": "0.00000000",
            "total": "0.00000000",
        },
    ]
    assert response["opening_house"][1] == {
        "account_key": "HOUSE/UNALLOCATED_ASSETS", "asset": "BTC", "amount": "0.012",
        "cost_basis": {
            "status": "UNKNOWN", "amount": None,
            "source": "SIGNED_QUANTITY_ONLY",
        },
    }
    assert response["symbol_universe"]["complete"] is True
    assert response["symbol_universe"]["coverage_status"] == "VERIFIED"
    assert response["symbol_universe"]["coverage_symbols"] == ["BTCUSDT", "ETHUSDT"]
    assert response["symbol_universe"]["markets"][1]["status"] == "BREAK"
    assert len(response["symbol_universe"]["provenance_hash"]) == 64
    assert response["symbol_universe"]["coverage_required_through"] == (
        datetime.fromtimestamp(1_999_900 / 1000, tz=timezone.utc).isoformat()
    )
    assert response["binance_environment"] == BINANCE_ENVIRONMENT


def test_spot_demo_exception_binds_configured_ascii_coverage_without_hiding_full_unicode_universe():
    transport = FakeTransport(pool_kind="SPOT", coverage_watermarks=[None])
    response = _service(
        transport,
        observations=[_spot_observation()],
        symbol_universes=[(
            ("BTCUSDT", "BTC", "USDT", "TRADING"),
            ("币安人生USDT", "币安人生", "USDT", "TRADING"),
        )],
        spot_coverage_symbols=("BTCUSDT",),
        allow_demo_uncovered_spot_reset=True,
    ).preview_reset(
        pool_id=POOL_ID, actor="admin", reason="operator-confirmed demo reset",
        **_allocation_config(),
    )

    assert response["symbol_universe"]["coverage_status"] == "DEMO_OPERATOR_RESET_EXCEPTION"
    assert response["symbol_universe"]["coverage_symbols"] == ["BTCUSDT"]
    assert [row["symbol"] for row in response["symbol_universe"]["markets"]] == [
        "BTCUSDT", "币安人生USDT",
    ]
    coverage_calls = [
        call for call in transport.calls
        if call[0] == "read_spot_universe_coverage"
    ]
    assert coverage_calls == [
        ("read_spot_universe_coverage", POOL_ID, ("BTCUSDT",)),
    ]


def test_spot_uncovered_coverage_remains_fail_closed_without_explicit_demo_exception():
    from nui.manager.accounting_admin import AccountingUnavailable

    transport = FakeTransport(pool_kind="SPOT", coverage_watermarks=[None])
    with pytest.raises(AccountingUnavailable, match="coverage"):
        _service(
            transport,
            observations=[_spot_observation()],
            spot_coverage_symbols=("BTCUSDT",),
        ).preview_reset(
            pool_id=POOL_ID, actor="admin", reason="reset",
            **_allocation_config(),
        )


def test_spot_uncovered_demo_exception_remains_fail_closed_outside_demo(monkeypatch):
    from nui.manager.accounting_admin import AccountingUnavailable
    from nui.sdk.venue_binance import resolve_accounting_binance_runtime

    monkeypatch.setenv("ACCOUNTING_BINANCE_MODE", "live")
    monkeypatch.setenv("STRATEGY_MODE", "live")
    monkeypatch.setenv("BINANCE_FAPI_BASE_URL", "https://fapi.binance.com")
    monkeypatch.setenv("BINANCE_SPOT_BASE_URL", "https://api.binance.com")
    runtime = resolve_accounting_binance_runtime()
    live_fingerprint = accounting_account_fingerprint(
        account_uid=ACCOUNT_UID_A,
        runtime=runtime,
    )
    transport = FakeTransport(pool_kind="SPOT", coverage_watermarks=[None])
    original_read_pool = transport.read_pool

    def read_live_pool(pool_id):
        pool = original_read_pool(pool_id)
        pool["account_fingerprint"] = live_fingerprint
        return pool

    transport.read_pool = read_live_pool
    with pytest.raises(AccountingUnavailable, match="coverage"):
        _service(
            transport,
            observations=[_spot_observation()],
            spot_coverage_symbols=("BTCUSDT",),
            allow_demo_uncovered_spot_reset=True,
        ).preview_reset(
            pool_id=POOL_ID, actor="admin", reason="reset",
            **_allocation_config(),
        )


def test_spot_preview_execute_hash_ignores_local_fetch_wall_clock():

    transport = FakeTransport(
        pool_kind="SPOT",
        coverage_watermarks=[
            SPOT_COVERAGE_WATERMARK,
            SPOT_COVERAGE_WATERMARK + timedelta(hours=1),
        ],
    )
    current = [datetime(2026, 10, 28, 0, 0, tzinfo=timezone.utc)]
    service = _service(
        transport,
        observations=[
            _spot_observation(
                fetched_at_ms=int(current[0].timestamp() * 1000),
                source_event_time_ms=1_772_000_000_123,
            ),
            _spot_observation(
                fetched_at_ms=int((current[0] + timedelta(seconds=1)).timestamp() * 1000),
                source_event_time_ms=1_772_000_000_123,
            ),
        ],
        clock=lambda: current[0],
    )
    preview = service.preview_reset(
        pool_id=POOL_ID, actor="admin", reason="deterministic spot reset",
        **_allocation_config(),
    )
    current[0] += timedelta(seconds=1)

    result = service.execute_reset(
        pool_id=POOL_ID,
        actor="admin",
        request=_reset_execution(
            preview_id=UUID(preview["preview_id"]),
            preview_token=preview["preview_token"],
            payload_hash=preview["payload_hash"],
            source_hash=preview["source_hash"],
            reason="deterministic spot reset",
        ),
    )

    assert result["state"] == "ACTIVE"
    activation = next(call[1] for call in transport.calls if call[0] == "activate_fixed_reset")
    assert activation["source_hash"] == preview["source_hash"]
    assert (
        activation["source_payload"]["account_evidence"]["source_event_time_ms"]
        == 1_772_000_000_123
    )
    assert activation["source_payload"]["binance_environment"] == BINANCE_ENVIRONMENT
    assert activation["source_payload"]["symbol_universe"] == preview["symbol_universe"]


def test_spot_execute_rejects_coverage_regressed_before_preview_requirement():
    from nui.manager.accounting_admin import AccountingUnavailable

    source_event_time_ms = 1_772_000_000_123
    required = datetime.fromtimestamp(source_event_time_ms / 1000, tz=timezone.utc)
    transport = FakeTransport(
        pool_kind="SPOT",
        coverage_watermarks=[required, required - timedelta(milliseconds=1)],
    )
    service = _service(
        transport,
        observations=[
            _spot_observation(source_event_time_ms=source_event_time_ms),
            _spot_observation(source_event_time_ms=source_event_time_ms),
        ],
    )
    preview = service.preview_reset(
        pool_id=POOL_ID, actor="admin", reason="reset", **_allocation_config(),
    )

    with pytest.raises(AccountingUnavailable, match="coverage"):
        service.execute_reset(
            pool_id=POOL_ID,
            actor="admin",
            request=_reset_execution(
                preview_id=UUID(preview["preview_id"]),
                preview_token=preview["preview_token"],
                payload_hash=preview["payload_hash"],
                source_hash=preview["source_hash"],
            ),
        )
    assert "activate_fixed_reset" not in [call[0] for call in transport.calls]


def test_spot_execute_rejects_new_uncovered_universe_symbol():
    from nui.manager.accounting_admin import AccountingUnavailable

    transport = FakeTransport(pool_kind="SPOT")

    def coverage(_pool_id, symbols):
        return None if "NEWUSDT" in symbols else SPOT_COVERAGE_WATERMARK

    transport.read_spot_universe_coverage = coverage
    service = _service(
        transport,
        observations=[_spot_observation(), _spot_observation()],
        symbol_universes=[
            (("BTCUSDT", "BTC", "USDT", "TRADING"),),
            (
                ("BTCUSDT", "BTC", "USDT", "TRADING"),
                ("NEWUSDT", "NEW", "USDT", "TRADING"),
            ),
        ],
    )
    preview = service.preview_reset(
        pool_id=POOL_ID, actor="admin", reason="reset", **_allocation_config(),
    )

    with pytest.raises(AccountingUnavailable, match="coverage"):
        service.execute_reset(
            pool_id=POOL_ID,
            actor="admin",
            request=_reset_execution(
                preview_id=UUID(preview["preview_id"]),
                preview_token=preview["preview_token"],
                payload_hash=preview["payload_hash"],
                source_hash=preview["source_hash"],
            ),
        )
    assert "activate_fixed_reset" not in [call[0] for call in transport.calls]


def test_spot_universe_drift_after_preview_conflicts():
    from nui.manager.accounting_admin import AccountingConflict

    transport = FakeTransport(pool_kind="SPOT")
    service = _service(
        transport,
        observations=[_spot_observation(), _spot_observation()],
        symbol_universes=[
            (("BTCUSDT", "BTC", "USDT", "TRADING"),),
            (
                ("BTCUSDT", "BTC", "USDT", "TRADING"),
                ("ETHUSDT", "ETH", "USDT", "TRADING"),
            ),
        ],
    )
    preview = service.preview_reset(
        pool_id=POOL_ID, actor="admin", reason="reset", **_allocation_config(),
    )

    with pytest.raises(AccountingConflict, match="refresh preview"):
        service.execute_reset(
            pool_id=POOL_ID,
            actor="admin",
            request=_reset_execution(
                preview_id=UUID(preview["preview_id"]),
                preview_token=preview["preview_token"],
                payload_hash=preview["payload_hash"],
                source_hash=preview["source_hash"],
            ),
        )


def test_spot_balance_drift_after_preview_conflicts_even_with_reused_raw_hash():
    from nui.manager.accounting_admin import AccountingConflict

    transport = FakeTransport(pool_kind="SPOT")
    service = _service(
        transport,
        observations=[
            _spot_observation(),
            _spot_observation(usdt_free="98.125", raw_payload_hash="spot-account"),
        ],
    )
    preview = service.preview_reset(
        pool_id=POOL_ID, actor="admin", reason="spot reset", **_allocation_config(),
    )

    with pytest.raises(AccountingConflict, match="evidence changed"):
        service.execute_reset(
            pool_id=POOL_ID,
            actor="admin",
            request=_reset_execution(
                preview_id=UUID(preview["preview_id"]),
                preview_token=preview["preview_token"],
                payload_hash=preview["payload_hash"],
                source_hash=preview["source_hash"],
            ),
        )


def test_order_drift_after_preview_conflicts_before_activation():
    from nui.manager.accounting_admin import AccountingConflict

    transport = FakeTransport()
    service = _service(
        transport,
        orders=[[], [{"symbol": "BTCUSDT", "orderId": 77}]],
    )
    preview = service.preview_reset(
        pool_id=POOL_ID, actor="admin", reason="reset", **_allocation_config(),
    )

    with pytest.raises(AccountingConflict, match="orderless"):
        service.execute_reset(
            pool_id=POOL_ID,
            actor="admin",
            request=_reset_execution(
                preview_id=UUID(preview["preview_id"]),
                preview_token=preview["preview_token"],
                payload_hash=preview["payload_hash"],
                source_hash=preview["source_hash"],
            ),
        )
    assert "activate_fixed_reset" not in [call[0] for call in transport.calls]


def test_spot_preview_requires_durable_complete_universe_coverage():
    from nui.manager.accounting_admin import AccountingUnavailable

    transport = FakeTransport(pool_kind="SPOT")
    transport.read_spot_universe_coverage = lambda *_args: None

    with pytest.raises(AccountingUnavailable, match="durable"):
        _service(transport, observations=[_spot_observation()]).preview_reset(
            pool_id=POOL_ID, actor="admin", reason="spot reset",
            **_allocation_config(),
        )


def test_preview_is_bound_to_signed_binance_account_uid():
    from nui.manager.accounting_admin import AccountingConflict

    transport = FakeTransport()
    service = _service(transport)
    service.fetch_spot_account = lambda: _spot_observation(account_uid=ACCOUNT_UID_B)
    with pytest.raises(AccountingConflict, match="account"):
        service.preview_reset(
            pool_id=POOL_ID, actor="admin", reason="wrong account",
            **_allocation_config(),
        )
    assert not any(call[0] == "create_fixed_preview" for call in transport.calls)


def test_reset_consumes_preview_before_final_signed_reread_and_activates_atomically():

    transport = FakeTransport()
    service = _service(transport, observations=[_futures_observation(), _futures_observation()])
    preview = service.preview_reset(
        pool_id=POOL_ID, actor="admin", reason="reset", **_allocation_config(),
    )
    before_execute = len(transport.calls)
    result = service.execute_reset(
        pool_id=POOL_ID,
        actor="admin",
        request=_reset_execution(
            preview_id=UUID(preview["preview_id"]),
            preview_token=preview["preview_token"],
            payload_hash=preview["payload_hash"],
            source_hash=preview["source_hash"],
            reason="reset",
        ),
    )
    execute_calls = transport.calls[before_execute:]
    assert execute_calls[0][0] == "consume_preview"
    assert execute_calls[-1][0] == "activate_fixed_reset"
    assert result["state"] == "ACTIVE"
    activation = execute_calls[-1][1]
    assert activation["baseline_amount"] == Decimal("421.123456789012345678")
    assert activation["source_hash"] == preview["source_hash"]
    assert activation["entry_authorization_enabled"] is False
    assert activation["capital_version"] == RESET_CAPITAL_VERSION
    assert activation["capital_hash"] == RESET_CAPITAL_HASH
    assert activation["targets"] == RESET_TARGETS


def test_execute_reset_rejects_reason_drift_and_fails_consumed_control():
    from nui.manager.accounting_admin import AccountingConflict

    transport = FakeTransport()
    service = _service(
        transport,
        observations=[_futures_observation(), _futures_observation()],
    )
    preview = service.preview_reset(
        pool_id=POOL_ID, actor="admin", reason="approved reason",
        **_allocation_config(),
    )
    before_execute = len(transport.calls)

    with pytest.raises(AccountingConflict, match="differs from preview"):
        service.execute_reset(
            pool_id=POOL_ID,
            actor="admin",
            request=_reset_execution(
                preview_id=UUID(preview["preview_id"]),
                preview_token=preview["preview_token"],
                payload_hash=preview["payload_hash"],
                source_hash=preview["source_hash"],
                reason="different reason",
            ),
        )

    execute_calls = transport.calls[before_execute:]
    assert [call[0] for call in execute_calls] == [
        "consume_preview", "read_pool", "fail_preview",
    ]
    failure = execute_calls[-1][1]
    assert failure["detail"] == "reset request differs from preview"
    assert failure["audit_payload"] == {
        "pool_id": POOL_ID,
        "reason": "different reason",
    }


def test_post_consume_payload_reconstruction_failure_marks_preview_failed_once(
    monkeypatch,
):
    from nui.manager import accounting_admin

    transport = FakeTransport()
    service = _service(
        transport,
        observations=[_futures_observation(), _futures_observation()],
    )
    source = service._source(POOL_ID)
    original = accounting_admin.AccountingConflict(
        "canonical execution payload is invalid"
    )

    def fail_reconstruction(**_kwargs):
        raise original

    monkeypatch.setattr(
        accounting_admin, "_fixed_reset_payload", fail_reconstruction,
    )
    before_execute = len(transport.calls)

    with pytest.raises(accounting_admin.AccountingConflict) as raised:
        service.execute_reset(
            pool_id=POOL_ID,
            actor="admin",
            request=_reset_execution(
                preview_id=UUID(PREVIEW_ID),
                preview_token="server-preview-token",
                payload_hash="a" * 64,
                source_hash=source["source_hash"],
            ),
        )

    assert raised.value is original
    execute_calls = transport.calls[before_execute:]
    assert [call[0] for call in execute_calls] == [
        "consume_preview", "read_pool", "fail_preview",
    ]
    failures = [call[1] for call in execute_calls if call[0] == "fail_preview"]
    assert failures == [{
        "preview_id": PREVIEW_ID,
        "operator_identity": "admin",
        "preview_token_hash": hashlib.sha256(
            b'"server-preview-token"'
        ).hexdigest(),
        "detail": "reset execution validation failed",
        "audit_payload": {
            "pool_id": POOL_ID,
            "failure": "AccountingConflict",
        },
    }]


@pytest.mark.parametrize("reason", [None, "", " "])
def test_reset_execution_rejects_null_or_blank_reason(reason):
    with pytest.raises((TypeError, ValueError), match="reason"):
        _reset_execution(
            preview_id=UUID(PREVIEW_ID),
            preview_token="server-preview-token",
            payload_hash="a" * 64,
            source_hash="b" * 64,
            reason=reason,
        )


def test_final_signed_drift_marks_consumed_control_failed_and_creates_no_epoch():
    from nui.manager.accounting_admin import AccountingConflict

    transport = FakeTransport()
    service = _service(
        transport,
        observations=[
            _futures_observation(raw_payload_hash="same-raw-hash"),
            _futures_observation(wallet="420", raw_payload_hash="same-raw-hash"),
        ],
    )
    preview = service.preview_reset(
        pool_id=POOL_ID, actor="admin", reason="reset", **_allocation_config(),
    )
    with pytest.raises(AccountingConflict, match="refresh preview"):
        service.execute_reset(
            pool_id=POOL_ID,
            actor="admin",
            request=_reset_execution(
                preview_id=UUID(preview["preview_id"]),
                preview_token=preview["preview_token"],
                payload_hash=preview["payload_hash"],
                source_hash=preview["source_hash"],
            ),
        )
    names = [call[0] for call in transport.calls]
    assert names.index("consume_preview") < names.index("fail_preview")
    assert "activate_fixed_reset" not in names


def test_preview_under_account_uid_a_cannot_activate_under_account_uid_b():
    from nui.manager.accounting_admin import AccountingConflict

    transport = FakeTransport()
    service = _service(
        transport,
        identity_observations=[
            _spot_observation(account_uid=ACCOUNT_UID_A),
            _spot_observation(account_uid=ACCOUNT_UID_B),
        ],
    )
    preview = service.preview_reset(
        pool_id=POOL_ID, actor="admin", reason="reset", **_allocation_config(),
    )
    with pytest.raises(AccountingConflict, match="account"):
        service.execute_reset(
            pool_id=POOL_ID,
            actor="admin",
            request=_reset_execution(
                preview_id=UUID(preview["preview_id"]),
                preview_token=preview["preview_token"],
                payload_hash=preview["payload_hash"],
                source_hash=preview["source_hash"],
            ),
        )
    assert "activate_fixed_reset" not in [call[0] for call in transport.calls]
    assert [call[0] for call in transport.calls][-1] == "fail_preview"


def test_api_key_rotation_with_same_signed_account_uid_can_activate():

    transport = FakeTransport()
    service = _service(
        transport,
        identity_observations=[
            _spot_observation(account_uid=ACCOUNT_UID_A),
            _spot_observation(account_uid=ACCOUNT_UID_A),
        ],
        observations=[_futures_observation(), _futures_observation()],
    )
    preview = service.preview_reset(
        pool_id=POOL_ID, actor="admin", reason="rotate key", **_allocation_config(),
    )
    result = service.execute_reset(
        pool_id=POOL_ID,
        actor="admin",
        request=_reset_execution(
            preview_id=UUID(preview["preview_id"]),
            preview_token=preview["preview_token"],
            payload_hash=preview["payload_hash"],
            source_hash=preview["source_hash"],
            reason="rotate key",
        ),
    )
    assert result["state"] == "ACTIVE"


def test_single_use_compare_and_swap_conflict_never_fetches_final_source():
    from nui.manager.accounting_admin import AccountingConflict

    transport = FakeTransport()
    transport.consume_result = False
    source_calls = []
    service = _service(transport)
    service.fetch_futures_account = lambda: source_calls.append("account")
    with pytest.raises(AccountingConflict):
        service.execute_reset(
            pool_id=POOL_ID,
            actor="admin",
            request=_reset_execution(
                preview_id=UUID(PREVIEW_ID), preview_token="stale",
                payload_hash="a" * 64, source_hash="b" * 64,
            ),
        )
    assert source_calls == []
    assert "fail_preview" not in [call[0] for call in transport.calls]


def test_router_models_forbid_extra_validate_ids_and_require_auth_csrf_and_admin(monkeypatch):
    from nui.manager.routers import accounting as router_module

    UUID(POOL_ID)
    body = router_module.ResetPreviewBody(reason="approved reset", **_allocation_config())
    assert body.reason == "approved reset"
    with pytest.raises(ValidationError):
        router_module.ResetPreviewBody(reason="missing targets")
    with pytest.raises(ValidationError):
        router_module.ResetPreviewBody(
            reason="noncanonical",
            targets=[{"strategy_id": "S3", "target_realized_wallet": "10.0"}],
        )
    with pytest.raises(ValidationError):
        router_module.ResetPreviewBody(
            reason="nonascii",
            targets=[{"strategy_id": "策略-α", "target_realized_wallet": "10.000"}],
        )
    with pytest.raises(ValidationError):
        router_module.ResetPreviewBody(
            reason="negative",
            targets=[{"strategy_id": "S3", "target_realized_wallet": "-10.000"}],
        )
    with pytest.raises(ValidationError):
        router_module.ResetPreviewBody(reason="approved", actor="attacker")
    with pytest.raises(ValidationError):
        router_module.ResetBody(
            preview_id=PREVIEW_ID, preview_token="x", payload_hash="a" * 64,
            source_hash="b" * 64, baseline="999", **_allocation_config(),
        )
    for route_path in (
        "/api/v1/accounting/pools/{pool_id}/reset/preview",
        "/api/v1/accounting/pools/{pool_id}/reset",
    ):
        route = next(route for route in router_module.router.routes if route.path == route_path)
        dependencies = {dep.call for dep in route.dependant.dependencies}
        assert router_module._require_authed_local in dependencies
        assert router_module.require_csrf_token in dependencies
        assert route.response_model is not None
    recon_route = next(
        route for route in router_module.router.routes
        if route.path.endswith("/reconciliation")
    )
    assert recon_route.response_model is router_module.ReconciliationResponse
    for model in (
        router_module.ResetPreviewResponse,
        router_module.ResetExecutionResponse,
        router_module.ReconciliationResponse,
        router_module.SignedBalanceEvidence,
        router_module.SymbolUniverseEvidence,
    ):
        assert model.model_config.get("extra") == "forbid"

    monkeypatch.setenv("NUI_RECOVERY_ADMINS", "approved-admin")
    with pytest.raises(HTTPException) as exc:
        router_module.preview_reset(
            UUID(POOL_ID), body, _auth={"sub": "ordinary"}, _csrf=None,
        )
    assert exc.value.status_code == 403


def test_transport_rolls_back_malformed_write_results_before_commit():
    from nui.manager.accounting_admin import AccountingAdminTransport, AccountingUnavailable

    class Cursor:
        def __init__(self, row):
            self.row = row

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, *_args):
            return None

        def fetchone(self):
            return self.row

    class Connection:
        autocommit = False

        def __init__(self, row):
            self.row = row
            self.commits = 0
            self.rollbacks = 0

        def cursor(self):
            return Cursor(self.row)

        def commit(self):
            self.commits += 1

        def rollback(self):
            self.rollbacks += 1

        def close(self):
            return None

    preview_connection = Connection(("not-a-uuid",))
    preview_transport = AccountingAdminTransport(
        dsn_loader=lambda: "postgresql://test",
        connector=lambda *_args, **_kwargs: preview_connection,
    )
    with pytest.raises(AccountingUnavailable, match="malformed"):
        preview_transport.create_fixed_preview(
            pool_id=POOL_ID, payload_hash="a" * 64, source_hash="b" * 64,
            operator_identity="admin", preview_token_hash="c" * 64,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
            audit_payload=_allocation_config(),
        )
    assert preview_connection.commits == 0
    assert preview_connection.rollbacks == 1

    activation_connection = Connection(({
        "preview_id": PREVIEW_ID, "epoch_id": "not-a-uuid",
        "reconciliation_id": "44444444-4444-4444-8444-444444444444",
        "state": "ACTIVE", "entry_authorization_enabled": False,
    },))
    activation_transport = AccountingAdminTransport(
        dsn_loader=lambda: "postgresql://test",
        connector=lambda *_args, **_kwargs: activation_connection,
    )
    with pytest.raises(AccountingUnavailable, match="malformed"):
        activation_transport.activate_fixed_reset(
            preview_id=PREVIEW_ID, operator_identity="admin",
            preview_token_hash="c" * 64, source_hash="b" * 64,
            credential_fingerprint="d" * 64,
            source_event_time=datetime.now(timezone.utc),
            fetched_at=datetime.now(timezone.utc), account_mode="single_asset",
            position_mode="hedge", baseline_amount=Decimal("1"), asset="USDT",
            spot_usdt_free=None, spot_usdt_locked=None, inventory=[],
            signed_balances=[], symbol_universe=None, source_payload={},
            risk_timezone="Asia/Dubai", audit_payload={},
            capital_version=RESET_CAPITAL_VERSION,
            capital_hash=RESET_CAPITAL_HASH,
            targets=RESET_TARGETS,
        )
    assert activation_connection.commits == 0
    assert activation_connection.rollbacks == 1


def test_accounting_manager_dsn_kind_isolated_from_coordinator(monkeypatch):
    from nui.manager import accounting_admin

    calls = []
    monkeypatch.setattr(
        accounting_admin,
        "resolve_dsn",
        lambda kind: calls.append(kind) or "postgresql://accounting_manager@db/nt_trading",
    )
    assert accounting_admin._load_accounting_manager_dsn().startswith("postgresql://accounting_manager")
    assert calls == ["accounting_manager"]


def test_database_reset_functions_are_fixed_search_path_atomic_and_manager_narrow():
    root = Path(__file__).resolve().parents[2]
    migration = re.sub(
        r"\s+", " ",
        (root / "alembic/versions/012_accounting_journal.py").read_text(),
    ).lower()
    for function in (
        "read_accounting_admin_pool",
        "read_accounting_spot_universe_coverage",
        "create_accounting_reset_preview",
        "consume_accounting_reset_preview",
        "finish_accounting_reset_preview",
        "activate_accounting_reset",
        "read_accounting_pool_reconciliation",
        "read_accounting_manager_account_model",
        "read_accounting_manager_health",
    ):
        assert f"function public.{function}" in migration
    assert "security definer set search_path = pg_catalog, public, pg_temp" in migration
    for action in (
        "accounting_reset_previewed", "accounting_reset_attempt",
        "accounting_reset_succeeded", "accounting_reset_failed",
    ):
        assert action in migration
    assert "'preparing'" in migration and "'active'" in migration
    assert "'opening_allocation'" in migration
    assert "house/unattributed" in migration
    assert "house/inventory:" in migration
    assert "grant execute on function public.activate_accounting_reset" in migration
    assert "to accounting_reset_intent" in migration
    assert "grant accounting_ingest to accounting_manager" not in migration

    fixed = re.sub(
        r"\s+", " ",
        (root / "alembic/versions/016_fixed_capital_reservations.py").read_text(),
    ).lower()
    assert "function public.create_fixed_accounting_reset_preview" in fixed
    assert "function public.activate_fixed_accounting_reset" in fixed
    assert "revoke execute on function public.activate_accounting_reset" in fixed
    assert (
        "grant execute on function public.activate_fixed_accounting_reset" in fixed
    )
    assert "to accounting_reset_intent" in fixed

    source = (root / "nui/manager/accounting_admin.py").read_text()
    for forbidden in (
        "INSERT INTO public.accounting_", "UPDATE public.accounting_",
        "DELETE FROM public.accounting_", 'resolve_dsn("accounting")',
    ):
        assert forbidden not in source


def test_distinct_accounting_manager_resolver_secret_and_role_provisioning():
    root = Path(__file__).resolve().parents[2]
    dsn = (root / "nui/sdk/dsn.py").read_text()
    compose = (root / "docker-compose.yml").read_text()
    grants = (root / "scripts/role-separation-grants.sql").read_text().lower()
    provision = (root / "scripts/provision-db-credentials.sh").read_text()
    assert '"accounting_manager": ["/run/secrets/accounting_manager_dsn"]' in dsn
    assert "ACCOUNTING_MANAGER_DSN_FILE" in dsn
    assert "ACCOUNTING_MANAGER_DSN_FILE: /run/secrets/accounting_manager_dsn" in compose
    assert "target: accounting_dsn" not in compose
    assert "grant accounting_reset_intent to accounting_manager" in grants
    assert "grant accounting_ingest to accounting_manager" not in grants
    assert "accounting_manager|accounting_manager_dsn|" in provision
    manager_secrets = yaml.safe_load(compose)["services"]["manager"]["secrets"]
    secret_sources = {
        item["source"] if isinstance(item, dict) else item for item in manager_secrets
    }
    assert secret_sources >= {
        "accounting_binance_api_key", "accounting_binance_api_secret",
    }
    assert not any("binance_demo_api_" in source for source in secret_sources)
    assert "grant accounting_reader to accounting_manager" not in grants
    assert "revoke accounting_reader from accounting_manager" in grants


def test_reconciliation_is_read_only_pool_authority_not_strategy_drift_writer():
    transport = FakeTransport()
    result = _service(transport).get_reconciliation(pool_id=POOL_ID)
    assert result["pool_id"] == POOL_ID
    assert result["status"] == "HEALTHY"
    assert [call[0] for call in transport.calls] == ["read_reconciliation"]
