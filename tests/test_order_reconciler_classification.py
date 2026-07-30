from __future__ import annotations

import json

from nui.manager.order_reconciler import (
    classify_open_orders,
    execute_cancel_candidates,
    fetch_latest_core_position_rows,
    persist_reconciliation_rows,
)


def _order(
    client_order_id: str,
    *,
    symbol: str = "XECUSDT",
    side: str = "SELL",
    order_type: str = "STOP_MARKET",
    order_id: str = "1001",
    reduce_only: bool = True,
    is_algo_order: bool = False,
) -> dict:
    return {
        "symbol": symbol,
        "side": side,
        "type": order_type,
        "status": "NEW",
        "origQty": "10",
        "stopPrice": "0.1",
        "clientOrderId": client_order_id,
        "orderId": order_id,
        "reduceOnly": reduce_only,
        "closePosition": False,
        "is_algo_order": is_algo_order,
    }


def test_owned_protective_order_with_active_position_is_kept() -> None:
    rows = classify_open_orders(
        broker_orders=[_order("O-20260722-010000-NT-S5-1")],
        live_trades=[
            {
                "strategy_id": "s5_elliotv5ho_30m_binance_nt",
                "symbol": "XEC",
                "direction": "long",
                "status": "open",
            }
        ],
        order_events=[],
        broker_positions=[],
    )

    assert len(rows) == 1
    assert rows[0]["classification"] == "PROTECTED_OPEN_POSITION"
    assert rows[0]["proposed_action"] == "keep"
    assert rows[0]["owner_strategy_id"] == "s5_elliotv5ho_30m_binance_nt"


def test_owned_protective_order_with_core_position_evidence_is_kept() -> None:
    rows = classify_open_orders(
        broker_orders=[_order("O-20260722-010000-NT-S3-9", symbol="AAVEUSDT")],
        live_trades=[],
        order_events=[],
        broker_positions=[],
        core_positions=[
            {
                "strategy_id": "s3_machete_v8b_binance_nt",
                "instrument_id": "AAVEUSDT-PERP.BINANCE",
                "side": "LONG",
                "is_open": True,
                "nt_position_id": "P-1",
                "quantity": "2.0",
                "unrealized_pnl": "3.25",
            }
        ],
    )

    assert rows[0]["classification"] == "PROTECTED_OPEN_POSITION"
    assert rows[0]["proposed_action"] == "keep"
    assert rows[0]["core_position"]["nt_position_id"] == "P-1"


def test_owned_protective_order_without_active_position_is_cancel_candidate() -> None:
    rows = classify_open_orders(
        broker_orders=[_order("O-20260722-010000-NT-S3-9", symbol="AAVEUSDT")],
        live_trades=[],
        order_events=[],
        broker_positions=[],
    )

    assert rows[0]["classification"] == "OWNED_ORPHAN_CONDITIONAL"
    assert rows[0]["proposed_action"] == "cancel_candidate"
    assert rows[0]["owner_strategy_id"] == "s3_machete_v8b_binance_nt"


def test_foreign_strategy_order_is_never_cancelled_for_current_strategy() -> None:
    rows = classify_open_orders(
        broker_orders=[_order("O-20260722-010000-NT-S8-125", symbol="ICNTUSDT")],
        live_trades=[],
        order_events=[],
        broker_positions=[],
        current_strategy_id="s4_ralli_v1_binance_nt",
    )

    assert rows[0]["classification"] == "FOREIGN_STRATEGY_ORDER"
    assert rows[0]["proposed_action"] == "manual_review"
    assert rows[0]["owner_strategy_id"] == "s8_elliotv5ho_5m_binance_nt"


def test_unknown_owner_is_manual_review() -> None:
    rows = classify_open_orders(
        broker_orders=[_order("abc123", symbol="UNIUSDT")],
        live_trades=[],
        order_events=[],
        broker_positions=[],
    )

    assert rows[0]["classification"] == "UNKNOWN_OWNER"
    assert rows[0]["proposed_action"] == "manual_review"


def test_conflicting_owner_evidence_is_manual_review() -> None:
    rows = classify_open_orders(
        broker_orders=[_order("O-20260722-010000-NT-S3-9", symbol="AAVEUSDT")],
        live_trades=[],
        order_events=[
            {
                "client_order_id": "O-20260722-010000-NT-S3-9",
                "strategy_id": "ElliotV5HO_30m_NTStrategy-S5",
            }
        ],
        broker_positions=[],
    )

    assert rows[0]["classification"] == "UNKNOWN_OWNER"
    assert rows[0]["proposed_action"] == "manual_review"
    assert "conflicting" in rows[0]["reason"].lower()


def test_entry_order_is_not_treated_as_orphan_protection() -> None:
    rows = classify_open_orders(
        broker_orders=[
            _order(
                "O-20260722-010000-NT-S5-1",
                side="BUY",
                order_type="LIMIT",
                reduce_only=False,
            )
        ],
        live_trades=[],
        order_events=[],
        broker_positions=[],
    )

    assert rows[0]["classification"] == "ENTRY_OR_WORKING_ORDER"
    assert rows[0]["proposed_action"] == "manual_review"


def test_cancel_execution_is_disabled_until_explicitly_enabled() -> None:
    rows = classify_open_orders(
        broker_orders=[_order("O-20260722-010000-NT-S3-9", symbol="AAVEUSDT")],
        live_trades=[],
        order_events=[],
        broker_positions=[],
    )
    calls = []

    result = execute_cancel_candidates(
        rows,
        cancel_enabled=False,
        cancel_order=lambda **kwargs: calls.append(kwargs) or {"status": "CANCELED"},
    )

    assert result == {"attempted": 0, "cancelled": 0, "failed": 0, "skipped": 1}
    assert calls == []


def test_cancel_execution_only_cancels_owned_orphan_conditionals() -> None:
    rows = classify_open_orders(
        broker_orders=[
            _order("O-20260722-010000-NT-S3-9", symbol="AAVEUSDT", order_id="1001"),
            _order("abc123", symbol="UNIUSDT", order_id="1002"),
        ],
        live_trades=[],
        order_events=[],
        broker_positions=[],
    )
    calls = []

    result = execute_cancel_candidates(
        rows,
        cancel_enabled=True,
        cancel_order=lambda **kwargs: calls.append(kwargs) or {"status": "CANCELED"},
    )

    assert result == {"attempted": 1, "cancelled": 1, "failed": 0, "skipped": 1}
    assert calls == [
        {
            "account_type": "futures",
            "symbol": "AAVEUSDT",
            "order_id": "1001",
            "orig_client_order_id": "O-20260722-010000-NT-S3-9",
            "is_algo_order": False,
        }
    ]


def test_algo_order_uses_client_algo_id_and_algo_id_for_owner_and_cancel() -> None:
    rows = classify_open_orders(
        broker_orders=[
            {
                "symbol": "AAVEUSDT",
                "side": "SELL",
                "orderType": "STOP_MARKET",
                "algoType": "CONDITIONAL",
                "algoId": "9001",
                "clientAlgoId": "O-20260722-010000-NT-S3-9",
                "triggerPrice": "85.75",
                "reduceOnly": True,
                "is_algo_order": True,
            }
        ],
        live_trades=[],
        order_events=[],
        broker_positions=[],
    )
    calls = []

    result = execute_cancel_candidates(
        rows,
        cancel_enabled=True,
        cancel_order=lambda **kwargs: calls.append(kwargs) or {"status": "CANCELED"},
    )

    assert rows[0]["classification"] == "OWNED_ORPHAN_CONDITIONAL"
    assert rows[0]["client_order_id"] == "O-20260722-010000-NT-S3-9"
    assert rows[0]["venue_order_id"] == "9001"
    assert rows[0]["stop_price"] == "85.75"
    assert rows[0]["is_algo_order"] is True
    assert result == {"attempted": 1, "cancelled": 1, "failed": 0, "skipped": 0}
    assert calls == [
        {
            "account_type": "futures",
            "symbol": "AAVEUSDT",
            "order_id": "9001",
            "orig_client_order_id": "O-20260722-010000-NT-S3-9",
            "is_algo_order": True,
        }
    ]


def test_active_position_keeps_newest_protection_and_cancels_older_duplicates() -> None:
    rows = classify_open_orders(
        broker_orders=[
            _order("O-20260722-010000-NT-S3-1", symbol="AAVEUSDT", order_id="1001", is_algo_order=True),
            _order("O-20260722-020000-NT-S3-2", symbol="AAVEUSDT", order_id="1002", is_algo_order=True),
        ],
        live_trades=[
            {
                "strategy_id": "s3_machete_v8b_binance_nt",
                "symbol": "AAVE",
                "direction": "long",
                "status": "open",
            }
        ],
        order_events=[],
        broker_positions=[],
    )

    by_order = {row["venue_order_id"]: row for row in rows}
    assert by_order["1002"]["classification"] == "PROTECTED_OPEN_POSITION"
    assert by_order["1002"]["proposed_action"] == "keep"
    assert by_order["1001"]["classification"] == "OWNED_ORPHAN_CONDITIONAL"
    assert by_order["1001"]["proposed_action"] == "cancel_candidate"
    assert "duplicate" in by_order["1001"]["reason"]


def test_broker_position_does_not_protect_cross_owner_order_when_pg_has_owner() -> None:
    rows = classify_open_orders(
        broker_orders=[
            _order("O-20260722-010000-NT-AT-1", symbol="AAVEUSDT", order_id="1001", is_algo_order=True),
        ],
        live_trades=[
            {
                "strategy_id": "s3_machete_v8b_binance_nt",
                "symbol": "AAVE",
                "direction": "long",
                "status": "open",
            }
        ],
        order_events=[],
        broker_positions=[
            {
                "logical_symbol": "AAVE",
                "direction": "long",
                "quantity": "0.4",
            }
        ],
    )

    assert rows[0]["owner_strategy_id"] == "at_v11_ho_binance_nt"
    assert rows[0]["classification"] == "OWNED_ORPHAN_CONDITIONAL"
    assert rows[0]["proposed_action"] == "cancel_candidate"


def test_reconciliation_log_persists_core_position_evidence_in_nt_state() -> None:
    class _DB:
        def __init__(self):
            self.calls = []

        def execute(self, sql, params=()):
            self.calls.append((sql, params))

        def commit(self):
            pass

    db = _DB()
    rows = [
        {
            "owner_strategy_id": "s3_machete_v8b_binance_nt",
            "symbol": "AAVE",
            "direction": "long",
            "classification": "PROTECTED_OPEN_POSITION",
            "severity": "INFO",
            "raw_order": {"orderId": "1001"},
            "core_position": {
                "nt_position_id": "P-1",
                "quantity": "2.0",
                "unrealized_pnl": "3.25",
            },
        }
    ]

    persist_reconciliation_rows(db, cycle_id="C1", rows=rows, summary={})

    nt_state = json.loads(db.calls[1][1][8])
    assert nt_state == {
        "source": "nt_core_position_snapshots",
        "matched": True,
        "nt_position_id": "P-1",
        "quantity": "2.0",
        "unrealized_pnl": "3.25",
    }


def test_fetch_latest_core_position_rows_is_schema_guarded():
    class _DB:
        def __init__(self):
            self.calls = []

        def execute(self, sql, params=()):
            self.calls.append((sql, params))
            if "to_regclass" in sql:
                return self
            raise AssertionError("must not query missing nt_core_position_snapshots")

        def fetchone(self):
            return {"core_table": None}

    rows = fetch_latest_core_position_rows(_DB())

    assert rows == []
