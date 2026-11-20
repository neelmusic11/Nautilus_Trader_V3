"""Atomic fixed-capital transfer contract tests."""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from datetime import datetime, timezone
import uuid

import pytest

from nui.manager import accounting_admin
from tests.accounting.test_012_accounting_journal import (
    _append,
    _manager_alembic,
    _pool_epoch,
    _posting,
    _reconcile,
    _snapshot,
    _venue_event,
    accounting_journal_pg,  # noqa: F401
)


def _vector(version=1, targets=None):
    targets = targets or [
        {"strategy_id": "S3", "target_realized_wallet": "1500.000"},
        {"strategy_id": "S4", "target_realized_wallet": "1000.000"},
    ]
    canonical = {"capital_version": version, "targets": targets}
    digest = hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("ascii")
    ).hexdigest()
    return canonical, digest


def test_manager_canonicalizes_complete_three_decimal_target_vector():
    vector, digest = _vector()
    assert accounting_admin.canonical_capital_target_vector(
        capital_version=1, targets=vector["targets"]
    ) == {**vector, "capital_hash": digest}


@pytest.mark.parametrize("targets", [
    [{"strategy_id": "S3", "target_realized_wallet": 1.0}],
    [{"strategy_id": "S3", "target_realized_wallet": "1"}],
    [{"strategy_id": "S3", "target_realized_wallet": "1.00"}],
    [{"strategy_id": "S3", "target_realized_wallet": "-1.000"}],
    [{"strategy_id": "S3", "target_realized_wallet": "1.000", "extra": "x"}],
    [{"strategy_id": "S3", "target_realized_wallet": "1.000"},
     {"strategy_id": "S3", "target_realized_wallet": "2.000"}],
])
def test_manager_rejects_noncanonical_target_aliases(targets):
    _, digest = _vector(targets=targets)
    with pytest.raises(ValueError):
        accounting_admin.canonical_capital_target_vector(
            capital_version=1, targets=targets
        )


def test_manager_rejects_noncanonical_input_order():
    vector, digest = _vector(targets=[
        {"strategy_id": "S4", "target_realized_wallet": "1.000"},
        {"strategy_id": "S3", "target_realized_wallet": "1.000"},
    ])
    with pytest.raises(ValueError):
        accounting_admin.canonical_capital_target_vector(
            capital_version=1, targets=vector["targets"]
        )


def _fixed_allocation(
    cursor, pool_id, epoch_id, strategy_id: str = "S3", *,
    safety_buffer_pct: str = "0.00", capital_policy_hash: str = "b" * 64,
    house_reserve_floor: str = "0.000", activation_state: str = "ACTIVE",
):
    cursor.execute("SELECT pool_key FROM accounting_pools WHERE id=%s", (pool_id,))
    pool_key = cursor.fetchone()[0]
    cursor.execute(
        "UPDATE accounting_pools SET eligibility_state='ELIGIBLE' WHERE id=%s",
        (pool_id,),
    )
    cursor.execute(
        "UPDATE accounting_epochs SET state='ACTIVE',allocation_config_hash=%s,"
        "tie_out_evidence=COALESCE(tie_out_evidence,'{}'::jsonb)||jsonb_build_object("
        "'capital_risk_policy',jsonb_build_object("
        "'freshness_max_age_ms',30000,'metadata_max_age_ms',900000,"
        "'house_reserve_floor',%s,"
        "'pool_safety_buffer','0.000')) WHERE id=%s",
        ("a" * 64, house_reserve_floor, epoch_id),
    )
    _append(
        cursor, epoch_id, None, "CAPITAL_TRANSFER", "0",
        [
            _posting("HOUSE", "HOUSE/UNATTRIBUTED", "CAPITAL_TRANSFER", "-500"),
            _posting("HOUSE", "HOUSE/RESERVE", "CAPITAL_TRANSFER", "500"),
        ], key=f"fixed-reserve-{uuid.uuid4()}",
    )
    opening = _append(
        cursor, epoch_id, None, "OPENING_ALLOCATION", "0",
        [
            _posting("STRATEGY", strategy_id, "OPENING_ALLOCATION", "100"),
            _posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "-100"),
        ], key=f"fixed-opening-{uuid.uuid4()}",
    )
    cursor.execute("SET LOCAL nt.accounting_reset_allocation_activation='on'")
    cursor.execute(
        "INSERT INTO strategy_capital_allocations("
        "pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
        "allocation_config_hash,allocation_basis,activation_state,"
        "activation_journal_event_id,opening_allocation,approved_capital_transfers,"
        "frozen_safety_buffer_pct,capital_policy_hash,"
        "effective_at,activated_at,actor,reason,audit_identity) VALUES("
        "%s,%s,%s,%s,NULL,1,%s,'FIXED_AMOUNT',%s,%s,100,0,"
        "%s,%s,clock_timestamp(),clock_timestamp(),'operator','fixed reset',%s)",
        (
            pool_id, epoch_id, pool_key, strategy_id, "a" * 64,
            activation_state, opening, Decimal(safety_buffer_pct), capital_policy_hash,
            f"fixed:{uuid.uuid4()}",
        ),
    )


def test_live_fixed_allocation_binds_its_exact_opening_event(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"fixed-opening-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        cursor.execute(
            "SELECT activation_journal_event_id FROM strategy_capital_allocations "
            "WHERE pool_id=%s AND epoch_id=%s AND strategy_id='S3'",
            (pool_id, epoch_id),
        )
        wrong_event_id = cursor.fetchone()[0]
        _append(
            cursor, epoch_id, None, "OPENING_ALLOCATION", "0",
            [
                _posting("STRATEGY", "S4", "OPENING_ALLOCATION", "100"),
                _posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "-100"),
            ], key=f"fixed-opening-s4-{uuid.uuid4()}",
        )
        cursor.execute("SET LOCAL nt.accounting_reset_allocation_activation='on'")
        with pytest.raises(Exception, match="exact opening journal evidence"):
            cursor.execute(
                "INSERT INTO strategy_capital_allocations("
                "pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
                "allocation_config_hash,allocation_basis,activation_state,"
                "activation_journal_event_id,opening_allocation,approved_capital_transfers,"
                "frozen_safety_buffer_pct,capital_policy_hash,"
                "effective_at,activated_at,actor,reason,audit_identity) VALUES("
                "%s,%s,%s,'S4',NULL,1,%s,'FIXED_AMOUNT','ACTIVE',%s,100,0,"
                "0,%s,clock_timestamp(),clock_timestamp(),'operator','fixed reset',%s)",
                (
                    pool_id, epoch_id, pool_key, "a" * 64, wrong_event_id,
                    "b" * 64, f"fixed:{uuid.uuid4()}",
                ),
            )


def test_live_house_floor_requires_deposit_excess_before_allocation(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"house-excess-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(
            cursor, pool_id, epoch_id, house_reserve_floor="400.000",
        )
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "house-excess", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        targets = [{"strategy_id": "S3", "target_realized_wallet": "105.000"}]
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.create_capital_adjustment_preview("
            "%s,'operator-a','needs deposit excess',%s::jsonb,%s,"
            "clock_timestamp()+interval '5 minutes')",
            (pool_id, json.dumps(targets), "4" * 64),
        )
        preview = cursor.fetchone()[0]
        with pytest.raises(Exception, match="HOUSE reserve"):
            cursor.execute(
                "SELECT public.execute_capital_adjustment("
                "%s,%s,'operator-a',%s,'needs deposit excess',%s::jsonb)",
                (pool_id, preview["preview_id"], "4" * 64, json.dumps(targets)),
            )
        cursor.execute(
            "SELECT public.fail_capital_adjustment_preview("
            "%s,%s,'operator-a',%s,'deposit required')",
            (pool_id, preview["preview_id"], "4" * 64),
        )
        assert cursor.fetchone()[0] is True
        cursor.execute("RESET ROLE")

        deposit = _venue_event(
            cursor, pool_id, epoch_id, f"deposit-{uuid.uuid4()}", "DEPOSIT", "10",
        )
        _append(
            cursor, epoch_id, deposit, "DEPOSIT", "10",
            [_posting("HOUSE", "HOUSE/RESERVE", "DEPOSIT", "10")],
            key=f"deposit:{deposit}",
        )
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.create_capital_adjustment_preview("
            "%s,'operator-a','allocate deposit excess',%s::jsonb,%s,"
            "clock_timestamp()+interval '5 minutes')",
            (pool_id, json.dumps(targets), "5" * 64),
        )
        funded_preview = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.execute_capital_adjustment("
            "%s,%s,'operator-a',%s,'allocate deposit excess',%s::jsonb)",
            (
                pool_id, funded_preview["preview_id"], "5" * 64,
                json.dumps(targets),
            ),
        )
        assert cursor.fetchone()[0]["capital_version"] == 1
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT sum(amount) FROM accounting_postings WHERE epoch_id=%s "
            "AND account_scope='HOUSE' AND account_key='HOUSE/RESERVE'",
            (epoch_id,),
        )
        assert cursor.fetchone()[0] == Decimal("405")


def test_live_capital_transfer_is_one_zero_sum_batch_and_replays_exactly(
    accounting_journal_pg,  # noqa: F811
):
    name, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"fixed-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _fixed_allocation(cursor, pool_id, epoch_id)
        targets = [{"strategy_id": "S3", "target_realized_wallet": "120.000"}]
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.create_capital_adjustment_preview("
            "%s,'operator-a','increase capital',%s::jsonb,%s,"
            "clock_timestamp()+interval '5 minutes')",
            (pool_id, json.dumps(targets), "1" * 64),
        )
        preview = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.execute_capital_adjustment("
            "%s,%s,'operator-a',%s,'increase capital',%s::jsonb)",
            (pool_id, preview["preview_id"], "1" * 64, json.dumps(targets)),
        )
        result = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT amount,event_type,idempotency_key FROM accounting_journal_events "
            "WHERE id=%s", (result["journal_event_id"],),
        )
        amount, event_type, identity = cursor.fetchone()
        assert (amount, event_type) == (Decimal("0"), "CAPITAL_TRANSFER")
        assert identity.startswith(f"capital-adjustment:{epoch_id}:1:")
        cursor.execute(
            "SELECT account_scope,account_key,amount FROM accounting_postings "
            "WHERE journal_event_id=%s ORDER BY account_scope DESC",
            (result["journal_event_id"],),
        )
        assert cursor.fetchall() == [
            ("STRATEGY", "S3", Decimal("20.000000000000000000")),
            ("HOUSE", "HOUSE/RESERVE", Decimal("-20.000000000000000000")),
        ]
        cursor.execute(
            "SELECT opening_allocation,approved_capital_transfers FROM "
            "strategy_capital_allocations WHERE epoch_id=%s AND strategy_id='S3'",
            (epoch_id,),
        )
        assert cursor.fetchone() == (
            Decimal("100.000000000000000000"), Decimal("20.000000000000000000"),
        )
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.execute_capital_adjustment("
            "%s,%s,'operator-a',%s,'increase capital',%s::jsonb)",
            (pool_id, preview["preview_id"], "1" * 64, json.dumps(targets)),
        )
        replay = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        assert replay["journal_event_id"] == result["journal_event_id"]
        assert replay["replayed"] is True
        targets_v2 = [{"strategy_id": "S3", "target_realized_wallet": "130.000"}]
        conflicting_v2 = [{
            "strategy_id": "S3", "target_realized_wallet": "140.000",
        }]
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.create_capital_adjustment_preview("
            "%s,'operator-a','second capital change',%s::jsonb,%s,"
            "clock_timestamp()+interval '5 minutes')",
            (pool_id, json.dumps(targets_v2), "2" * 64),
        )
        preview_v2 = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.create_capital_adjustment_preview("
            "%s,'operator-a','conflicting capital change',%s::jsonb,%s,"
            "clock_timestamp()+interval '5 minutes')",
            (pool_id, json.dumps(conflicting_v2), "3" * 64),
        )
        conflict = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.execute_capital_adjustment("
            "%s,%s,'operator-a',%s,'second capital change',%s::jsonb)",
            (pool_id, preview_v2["preview_id"], "2" * 64, json.dumps(targets_v2)),
        )
        result_v2 = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.execute_capital_adjustment("
            "%s,%s,'operator-a',%s,'increase capital',%s::jsonb)",
            (pool_id, preview["preview_id"], "1" * 64, json.dumps(targets)),
        )
        later_replay = cursor.fetchone()[0]
        assert later_replay["journal_event_id"] == result["journal_event_id"]
        assert later_replay["replayed"] is True
        with pytest.raises(Exception, match="version is stale"):
            cursor.execute(
                "SELECT public.execute_capital_adjustment("
                "%s,%s,'operator-a',%s,'conflicting capital change',%s::jsonb)",
                (
                    pool_id, conflict["preview_id"], "3" * 64,
                    json.dumps(conflicting_v2),
                ),
            )
        cursor.execute(
            "SELECT public.fail_capital_adjustment_preview("
            "%s,%s,'operator-a',%s,'stale same-version conflicting hash')",
            (pool_id, conflict["preview_id"], "3" * 64),
        )
        assert cursor.fetchone()[0] is True
        cursor.execute("RESET ROLE")
        _append(
            cursor, epoch_id, None, "TRADE_REALIZED_PNL", "0",
            [
                _posting("STRATEGY", "S3", "TRADE_REALIZED_PNL", "20"),
                _posting("HOUSE", "HOUSE/UNATTRIBUTED", "TRADE_REALIZED_PNL", "-20"),
            ], key=f"fixed-profit-{uuid.uuid4()}",
        )
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, "profit-distribution", wallet="500",
            fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id, expected="500", observed="500",
            source_fresh_at=fresh_at,
        )
        reduction = [{"strategy_id": "S3", "target_realized_wallet": "140.000"}]
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.create_capital_adjustment_preview("
            "%s,'operator-a','withdraw profit',%s::jsonb,%s,"
            "clock_timestamp()+interval '5 minutes')",
            (pool_id, json.dumps(reduction), "4" * 64),
        )
        reduction_preview = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.execute_capital_adjustment("
            "%s,%s,'operator-a',%s,'withdraw profit',%s::jsonb)",
            (
                pool_id, reduction_preview["preview_id"], "4" * 64,
                json.dumps(reduction),
            ),
        )
        reduction_result = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT capital_adjustment_version FROM accounting_epochs WHERE id=%s",
            (epoch_id,),
        )
        assert cursor.fetchone() == (3,)
        cursor.execute(
            "SELECT count(*) FROM accounting_journal_events WHERE pool_id=%s "
            "AND idempotency_key LIKE 'capital-adjustment:%%'", (pool_id,),
        )
        assert cursor.fetchone() == (3,)
        cursor.execute(
            "SELECT account_scope,account_key,amount FROM accounting_postings "
            "WHERE journal_event_id=%s ORDER BY account_scope DESC",
            (reduction_result["journal_event_id"],),
        )
        assert cursor.fetchall() == [
            ("STRATEGY", "S3", Decimal("-10")),
            ("HOUSE", "HOUSE/RESERVE", Decimal("10")),
        ]
        cursor.execute(
            "SELECT lifecycle_state FROM account_reconciliation_runs "
            "WHERE id=%s ORDER BY id",
            (conflict["preview_id"],),
        )
        assert cursor.fetchall() == [("FAILED",)]
        assert result_v2["journal_event_id"] != result["journal_event_id"]
        refused = _manager_alembic(name, "downgrade 015_fix_nui_pnl_misattribution")
        assert refused.returncode != 0
        assert "refusing downgrade 016" in refused.stdout + refused.stderr
        cursor.execute("SELECT version_num FROM alembic_version")
        assert cursor.fetchone() == ("019_accounting_source_settlement",)
