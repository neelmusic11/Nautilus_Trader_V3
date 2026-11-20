"""Contracts for Alembic 014's Phase-3 strategy-accounting extension."""
from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import re
import uuid

import pytest

from tests.accounting.test_012_accounting_journal import (
    _append,
    _database_at_accounting_observation,
    _manager_alembic,
    _posting,
    _pool_epoch,
    _snapshot,
    _venue_event,
    accounting_journal_pg,  # noqa: F401
)


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "alembic/versions/014_extend_strategy_accounting.py"
TABLES = {"strategy_capital_allocations", "strategy_inventory_lots"}
CONFIG_HASH_1 = "1" * 64
CONFIG_HASH_2 = "2" * 64


def _migration() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _compact(value: str) -> str:
    return re.sub(r"\s+", " ", value).lower()


def _set_epoch_baseline(cursor, pool_id, epoch_id, amount: str, identity: str) -> None:
    snapshot_id = _snapshot(cursor, pool_id, epoch_id, identity, wallet=amount)
    cursor.execute(
        "UPDATE accounting_epochs SET baseline_wallet=%s,baseline_snapshot_id=%s,"
        "baseline_source_hash=%s WHERE id=%s",
        (Decimal(amount), snapshot_id, f"snapshot-{identity}", epoch_id),
    )


def _set_allocation_display_authority(
    cursor,
    pool_id,
    epoch_id,
    config_hash: str,
) -> None:
    cursor.execute(
        "UPDATE accounting_pools SET eligibility_state='ELIGIBLE' WHERE id=%s",
        (pool_id,),
    )
    cursor.execute(
        "UPDATE accounting_epochs SET state='ACTIVE',allocation_config_hash=%s WHERE id=%s",
        (config_hash, epoch_id),
    )


def _activate_epoch_for_allocations(
    cursor,
    pool_id,
    epoch_id,
    amount: str,
    identity: str,
    config_hash: str,
) -> None:
    _set_epoch_baseline(cursor, pool_id, epoch_id, amount, identity)
    _set_allocation_display_authority(cursor, pool_id, epoch_id, config_hash)


def test_revision_014_records_numbering_only_deviation_and_creates_only_two_tables() -> None:
    source = _migration()
    compact = _compact(source)
    assert 'revision = "014_extend_strategy_accounting"' in source
    assert 'down_revision = "013_accounting_transfer_type"' in source
    assert "numbering-only deviation" in compact
    assert "013_accounting_transfer_event_type.py" in source
    assert set(re.findall(r'op\.create_table\(\s*"([^"]+)"', source)) == TABLES
    for forbidden in (
        "strategy_capital_accounts",
        "strategy_order_intents",
        "strategy_position_claims",
        "capital_reservations",
    ):
        assert f'op.create_table(\n        "{forbidden}"' not in source


def test_schema_uses_exact_decimal_allocation_lot_and_order_evidence() -> None:
    compact = _compact(_migration())
    assert "numeric(38, 18)" in compact
    for field in (
        "allocation_pct", "allocation_version", "allocation_config_hash",
        "opening_allocation", "approved_capital_transfers", "frozen_allocated_budget",
        "base_quantity", "cost_amount", "remaining_base_quantity",
        "remaining_cost_amount", "consumed_cost_amount", "fee_amount",
        "request_id", "desired_capital", "desired_quantity", "desired_notional",
        "requested_leverage", "margin_mode", "price_evidence", "venue_trade_id",
        "venue_fill_id", "venue_event_id", "position_id", "venue_position_id",
        "commission_asset", "commission_currency", "commission_amount",
        "fee_price", "fee_price_source",
        "signed_quantity", "quantity_at_ns", "expected_leg_count",
        "margin_type", "evidence_source",
    ):
        assert field in compact
    assert "double precision" not in compact
    assert "entry_intent" in compact
    assert "house/reserve" in compact
    assert "house/unattributed" in compact
    assert "house/rounding" in compact
    assert "house/unallocated_assets" in compact


def test_schema_binds_active_allocations_to_canonical_journal_evidence() -> None:
    compact = _compact(_migration())
    assert "activation_journal_event_id" in compact
    assert "fk_strategy_capital_allocation_activation_journal" in compact
    assert "uq_strategy_capital_allocation_active" in compact
    assert "house/reserve" in compact
    assert "ck_accounting_posting_house_account_key" in compact
    assert "opening_allocation" in compact
    assert "capital_transfer" in compact
    assert "active strategy allocation requires canonical journal evidence" in compact
    assert "epoch_baseline is null" in compact
    assert "unrounded_opening := epoch_baseline * new.allocation_pct / 100" in compact
    assert "expected_opening := trunc(unrounded_opening, 3)" in compact
    assert "house/rounding" in compact
    for prerequisite in (
        "authoritative_pool_key is distinct from new.pool_key",
        "epoch_state is distinct from 'active'",
        "pool_eligibility is distinct from 'eligible'",
        "epoch_config_hash is null",
        "new.allocation_config_hash is distinct from epoch_config_hash",
    ):
        assert prerequisite in compact


def test_replay_keys_are_pool_and_instrument_scoped_without_nullable_identity_bypass() -> None:
    compact = _compact(_migration())
    assert '"pool_id", "instrument_id", "venue_trade_id"' in compact
    assert '"pool_id", "instrument_id", "venue_fill_id"' in compact
    assert '"pool_id", "instrument_id", "venue_event_id"' in compact
    assert '"pool_id", "instrument_id", "trade_id"' in compact
    assert '"pool_id", "instrument_id", "venue_order_id", "venue_trade_id"' not in compact
    assert '"pool_id", "instrument_id", "venue_order_id", "venue_fill_id"' not in compact
    assert '"pool_id", "instrument_id", "venue_order_id", "trade_id"' not in compact
    assert "venue_trade_id is null or (pool_id is not null" in compact
    assert "venue_fill_id is null or (pool_id is not null" in compact
    assert "venue_event_id is null or (pool_id is not null" in compact
    assert compact.count("venue_order_id is not null and length(trim(venue_order_id)) > 0") >= 3


def test_order_identity_and_claim_lifecycle_are_database_enforced() -> None:
    compact = _compact(_migration())
    for field in (
        "new.event_type is distinct from old.event_type",
        "new.strategy_id is distinct from old.strategy_id",
        "new.instrument_id is distinct from old.instrument_id",
        "new.client_order_id is distinct from old.client_order_id",
        "new.side is distinct from old.side",
    ):
        assert field in compact
    assert "if tg_op = 'delete' and (" in compact
    assert "old.request_id is not null" in compact
    assert "venue_position_id = instrument_id || '-' || position_side" in compact
    assert "active = (lifecycle_state <> 'released')" in compact


def test_order_events_epoch_foreign_key_is_pool_scoped() -> None:
    compact = _compact(_migration())
    assert "fk_order_events_strategy_accounting_epoch_pool" in compact
    assert '"order_events", "accounting_epochs", ["epoch_id", "pool_id"], ["id", "pool_id"]' in compact
    assert "fk_order_events_strategy_accounting_epoch\"" not in compact
    assert "uq_order_events_entry_intent_client" in compact


def test_claim_rekey_is_history_preserving_exact_side_and_lock_serialized() -> None:
    compact = _compact(_migration())
    for field in (
        "claim_id", "request_id", "pool_key", "epoch_id", "position_side",
        "venue_position_id", "reservation_id", "lifecycle_state", "released_at",
    ):
        assert field in compact
    assert "drop constraint strategy_instrument_claims_pkey" in compact
    assert "drop index if exists public.uq_strategy_instrument_claims_one_active_owner" in compact
    assert "legacy:" in compact
    assert "binance_usdtm_futures" in compact
    assert "pg_advisory_xact_lock" in compact
    assert "hashtextextended" in compact
    assert "both" in compact and "long" in compact and "short" in compact
    assert "conflicting strategy instrument claim" in compact
    assert "pg_catalog.lower(existing.pool_key) = pg_catalog.lower(new.pool_key)" in compact
    assert "pg_catalog.upper(existing.instrument_id) = pg_catalog.upper(new.instrument_id)" in compact
    assert "lower(pool_key), upper(instrument_id), position_side" in compact


def test_security_is_owner_fixed_path_revoke_then_named_grants() -> None:
    compact = _compact(_migration())
    assert "security definer set search_path = pg_catalog, public, pg_temp" in compact
    assert "owner to accounting_owner" in compact
    for table in TABLES:
        assert f"alter table public.{table} owner to accounting_owner" in compact
        assert f"revoke all on table public.{table} from public" in compact
    assert "revoke all on table public.strategy_instrument_claims from public" in compact
    assert "revoke all on table public.order_events from public" in compact
    assert "grant insert (event_type" in compact
    assert "grant select on table public.strategy_instrument_claims to strategy_user" in compact
    assert "grant update (request_id" not in compact


def test_entry_intent_and_capital_snapshot_use_named_definer_capabilities() -> None:
    compact = _compact(_migration())
    assert "function public.record_strategy_entry_intent(" in compact
    assert "function public.read_strategy_capital_snapshot(" in compact
    assert "security definer set search_path = pg_catalog, public, pg_temp" in compact
    assert "grant execute on function public.record_strategy_entry_intent" in compact
    assert "grant execute on function public.read_strategy_capital_snapshot" in compact
    assert "to strategy_user" in compact
    assert "grant insert (request_id" not in compact
    assert "(requested_leverage is null and margin_mode is null)" in compact
    assert "(requested_leverage is not null and requested_leverage > 0" in compact
    assert "side is not null and side in ('buy','sell')" in compact
    assert "position_side is not null and position_side in ('long','short','both')" in compact


def test_fill_evidence_and_zero_net_attribution_use_named_protected_capabilities() -> None:
    compact = _compact(_migration())
    assert "reclassifies_event_id" in compact
    assert "fk_accounting_journal_reclassification_domain" in compact
    assert "uq_accounting_journal_one_reclassification" in compact
    assert "function public.record_strategy_fill_evidence(" in compact
    assert "function public.record_strategy_funding_evidence(" in compact
    assert "function public.append_strategy_attribution_event(" in compact
    assert "function public.append_attributed_event_compensation_pair(" in compact
    assert "strategy attribution must be zero-net" in compact
    assert "original economics are not wholly house/unattributed" in compact
    assert "grant execute on function public.record_strategy_fill_evidence" in compact
    assert "grant execute on function public.record_strategy_funding_evidence" in compact
    assert ") to strategy_user" in compact
    assert "grant execute on function public.append_strategy_attribution_event" in compact
    assert "grant execute on function public.append_attributed_event_compensation_pair" in compact
    assert "to accounting_ingest" in compact
    assert "atomic compensation requires one exact attribution/root pair" in compact
    assert "with recursive correction_chain as" in compact
    assert "atomic compensation requires current corresponding correction-chain tips" in compact
    assert "drop function public.append_attributed_event_compensation_pair(" in compact
    assert "reclassifies_event_id is null or (source_event_id is null" in compact


def test_live_funding_fee_leg_append_is_exact_protected_and_idempotent(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    call = (
        "SELECT public.record_strategy_funding_evidence("
        "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
    )
    values = (
        "BTCUSDT-PERP.BINANCE-LONG", "S3-NT-001", "BTCUSDT-PERP.BINANCE",
        "LONG", Decimal("0.01"), 1_800_000_000_000_000_000,
        1_800_000_000_000_000_123, 1, "ISOLATED",
        "BINANCE_ACCOUNT_UPDATE_FUNDING_FEE",
    )
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception):
            cursor.execute(
                "INSERT INTO funding_adjustments "
                "(position_id,strategy_id,instrument_id,adjustment_type,pnl_change,"
                "ts_event,ts_init,position_side,signed_quantity,quantity_at_ns,"
                "expected_leg_count,margin_type,evidence_source) VALUES "
                "('forbidden','S3','BTCUSDT-PERP.BINANCE',2,NULL,1,1,'LONG',"
                "1,1,1,'ISOLATED','BINANCE_ACCOUNT_UPDATE_FUNDING_FEE')"
            )
        cursor.execute(call, values)
        adjustment_id = cursor.fetchone()[0]
        cursor.execute(call, values)
        assert cursor.fetchone() == (adjustment_id,)
        with pytest.raises(Exception, match="funding evidence is immutable|permission denied"):
            cursor.execute(
                "UPDATE funding_adjustments SET strategy_id='S_OTHER' WHERE id=%s",
                (adjustment_id,),
            )
        conflicting = list(values)
        conflicting[4] = Decimal("0.02")
        with pytest.raises(Exception, match="replay differs"):
            cursor.execute(call, conflicting)
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT pnl_change,position_side,signed_quantity,quantity_at_ns,"
            "expected_leg_count,margin_type,evidence_source "
            "FROM funding_adjustments WHERE id=%s",
            (adjustment_id,),
        )
        assert cursor.fetchone() == (
            None, "LONG", Decimal("0.010000000000000000"),
            values[5], values[7], values[8], values[9],
        )


def test_live_funding_evidence_enriches_legacy_row_without_losing_pnl(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    values = (
        "ETHUSDT-PERP.BINANCE-SHORT", "S4-NT-001", "ETHUSDT-PERP.BINANCE",
        "SHORT", Decimal("-2.5"), 1_800_100_000_000_000_000,
        1_800_100_000_000_000_123, 1, "ISOLATED",
        "BINANCE_ACCOUNT_UPDATE_FUNDING_FEE",
    )
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "INSERT INTO funding_adjustments "
            "(position_id,strategy_id,instrument_id,adjustment_type,pnl_change,"
            "cumulative_pnl,ts_event,ts_init) VALUES (%s,%s,%s,2,%s,%s,%s,%s) "
            "RETURNING id",
            (*values[:3], Decimal("-0.25"), Decimal("1.5"), values[5], values[6]),
        )
        legacy_id = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.record_strategy_funding_evidence("
            + ",".join(["%s"] * 10) + ")",
            values,
        )
        assert cursor.fetchone() == (legacy_id,)
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT pnl_change,cumulative_pnl,position_side,signed_quantity,"
            "evidence_source FROM funding_adjustments WHERE id=%s",
            (legacy_id,),
        )
        assert cursor.fetchone() == (
            Decimal("-0.25000000"), Decimal("1.50000000"), "SHORT",
            Decimal("-2.500000000000000000"),
            "BINANCE_ACCOUNT_UPDATE_FUNDING_FEE",
        )


def test_live_funding_adjustment_merges_after_exact_and_fails_on_conflict(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    exact = (
        "SOLUSDT-PERP.BINANCE-LONG", "S8-NT-001", "SOLUSDT-PERP.BINANCE",
        "LONG", Decimal("3"), 1_800_200_000_000_000_000,
        1_800_200_000_000_000_123, 1, "ISOLATED",
        "BINANCE_ACCOUNT_UPDATE_FUNDING_FEE",
    )
    adjustment = (
        exact[0], exact[1], exact[2], Decimal("-0.12345678"), None,
        exact[5], exact[6],
    )
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.record_strategy_funding_evidence("
            + ",".join(["%s"] * 10) + ")",
            exact,
        )
        exact_id = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.record_strategy_funding_adjustment("
            + ",".join(["%s"] * 7) + ")",
            adjustment,
        )
        assert cursor.fetchone() == (exact_id,)
        cursor.execute(
            "SELECT public.record_strategy_funding_adjustment("
            + ",".join(["%s"] * 7) + ")",
            adjustment,
        )
        assert cursor.fetchone() == (exact_id,)
        with pytest.raises(Exception, match="replay differs"):
            cursor.execute(
                "SELECT public.record_strategy_funding_adjustment("
                + ",".join(["%s"] * 7) + ")",
                (*adjustment[:3], Decimal("-0.87654321"), *adjustment[4:]),
            )
        pnl_only = (
            "XRPUSDT-PERP.BINANCE-LONG", "S5-NT-001", "XRPUSDT-PERP.BINANCE",
            Decimal("0.01000000"), None, exact[5] + 1, exact[6] + 1,
        )
        cursor.execute(
            "SELECT public.record_strategy_funding_adjustment("
            + ",".join(["%s"] * 7) + ")",
            pnl_only,
        )
        pnl_only_id = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT pnl_change,position_side,evidence_source FROM funding_adjustments "
            "WHERE id IN (%s,%s) ORDER BY id",
            (exact_id, pnl_only_id),
        )
        assert cursor.fetchall() == [
            (Decimal("-0.12345678"), "LONG", "BINANCE_ACCOUNT_UPDATE_FUNDING_FEE"),
            (Decimal("0.01000000"), None, None),
        ]


def test_live_fill_evidence_and_attribution_are_exact_idempotent_and_least_privilege(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    fill_call = (
        "SELECT public.record_strategy_fill_evidence("
        "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
    )
    with connection.cursor() as cursor:
        pool_key = f"attribution-014-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT public.record_strategy_entry_intent("
            "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                pool_key, "S3", "request-3", "client-3",
                "BTCUSDT-PERP.BINANCE", "BUY", "LONG", "TRADER",
                Decimal("10"), Decimal("0.001"), Decimal("10"), None, None,
                Decimal("10000"), "test-price", "2026-10-29 00:00:00+00",
                "config-hash", "MARKET",
            ),
        )
        assert cursor.fetchone()[0] is not None
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
            "venue_order_id,ts_event,ts_init) VALUES "
            "('FILLED','TRADER','S3-NT-001','BTCUSDT-PERP.BINANCE','client-3',"
            "'venue-order-3',1700000000000000000,1700000000000000001) RETURNING id"
        )
        order_event_id = cursor.fetchone()[0]
        fill_values = (
            order_event_id, pool_key, "S3-NT-001", "client-3", "BTCUSDT-PERP.BINANCE",
            "venue-order-3", "991", "fill-991", "event-991", "position-3",
            "BTCUSDT-PERP.BINANCE-LONG", "LONG",
            # Exact BNB fee identity must survive without fabricated conversion.
            Decimal("0.000456789012345678"), "BNB", "USDT", None, None, None,
        )
        cursor.execute(fill_call, fill_values)
        assert cursor.fetchone() == (order_event_id,)
        cursor.execute(fill_call, fill_values)
        assert cursor.fetchone() == (order_event_id,)
        conflicting = list(fill_values)
        conflicting[12] = Decimal("0.2")
        with pytest.raises(Exception, match="replay differs"):
            cursor.execute(fill_call, conflicting)
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT pool_id,epoch_id,venue_trade_id,commission_amount,"
            "commission_asset,commission_currency,fee_price,position_side "
            "FROM order_events WHERE id=%s", (order_event_id,),
        )
        assert cursor.fetchone() == (
            pool_id, epoch_id, "991", Decimal("0.000456789012345678"),
            "BNB", "USDT", None, "LONG",
        )
        cursor.execute(
            "SELECT intent.strategy_id,fill.strategy_id "
            "FROM order_events AS fill JOIN order_events AS intent "
            "ON intent.event_type='ENTRY_INTENT' "
            "AND intent.pool_id=fill.pool_id AND intent.epoch_id=fill.epoch_id "
            "AND intent.client_order_id=fill.client_order_id "
            "AND intent.instrument_id=fill.instrument_id "
            "AND intent.position_side=fill.position_side "
            "WHERE fill.id=%s",
            (order_event_id,),
        )
        assert cursor.fetchone() == ("S3", "S3-NT-001")

        source_id = _venue_event(
            cursor, pool_id, epoch_id, "income-991", "COMMISSION", "-0.123456789012345678"
        )
        original_id = _append(
            cursor, epoch_id, source_id, "COMMISSION", "-0.123456789012345678",
            [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "-0.123456789012345678")],
            key="venue:income-991",
        )
        postings = [
            _posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "0.123456789012345678"),
            _posting("STRATEGY", "S3", "COMMISSION", "-0.123"),
            _posting("HOUSE", "HOUSE/ROUNDING", "ROUNDING", "-0.000456789012345678"),
        ]
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception):
            cursor.execute(
                "SELECT public.append_strategy_attribution_event(%s,%s,%s,%s::jsonb)",
                (epoch_id, original_id, "attribution:venue:income-991", json.dumps(postings)),
            )
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE accounting_ingest")
        cursor.execute(
            "SELECT public.append_strategy_attribution_event(%s,%s,%s,%s::jsonb)",
            (epoch_id, original_id, "attribution:venue:income-991", json.dumps(postings)),
        )
        attribution_id = cursor.fetchone()[0]
        cursor.execute(
            "SELECT public.append_strategy_attribution_event(%s,%s,%s,%s::jsonb)",
            (epoch_id, original_id, "attribution:venue:income-991", json.dumps(postings)),
        )
        assert cursor.fetchone() == (attribution_id,)
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT amount,reclassifies_event_id,source_event_id,compensates_event_id "
            "FROM accounting_journal_events WHERE id=%s", (attribution_id,),
        )
        assert cursor.fetchone() == (Decimal("0E-18"), original_id, None, None)
        cursor.execute(
            "SELECT account_scope,account_key,component,amount "
            "FROM accounting_postings WHERE journal_event_id IN (%s,%s) "
            "ORDER BY created_at,id", (original_id, attribution_id),
        )
        rows = cursor.fetchall()
        assert sum((row[3] for row in rows), Decimal("0")) == Decimal("-0.123456789012345678")
        assert sum((row[3] for row in rows if row[0] == "HOUSE" and row[1] == "HOUSE/UNATTRIBUTED"), Decimal("0")) == 0

        exact_source_id = _venue_event(
            cursor, pool_id, epoch_id, "income-exact", "COMMISSION", "-1.001"
        )
        exact_original_id = _append(
            cursor, epoch_id, exact_source_id, "COMMISSION", "-1.001",
            [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "-1.001")],
            key="venue:income-exact",
        )
        exact_postings = [
            _posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "1.001"),
            _posting("STRATEGY", "S3", "COMMISSION", "-1.001"),
        ]
        cursor.execute("SET ROLE accounting_ingest")
        cursor.execute(
            "SELECT public.append_strategy_attribution_event(%s,%s,%s,%s::jsonb)",
            (epoch_id, exact_original_id, "attribution:venue:income-exact", json.dumps(exact_postings)),
        )
        assert cursor.fetchone()[0] is not None
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT strategy_id,fee_pnl,loss_contribution,realized_wallet,"
            "unattributed_balance,rounding_balance,loss_contribution_rank "
            "FROM public.strategy_capital_pnl_summary(%s,%s,%s,true) "
            "WHERE row_kind='STRATEGY'",
            ("USDT", None, pool_key),
        )
        assert cursor.fetchone() == (
            "S3", Decimal("-1.124"), Decimal("-1.124"), Decimal("-1.124"),
            Decimal("0"), Decimal("-0.000456789012345678"), 1,
        )

        invalid_source_id = _venue_event(
            cursor, pool_id, epoch_id, "income-large-rounding", "COMMISSION", "-1.0015"
        )
        invalid_original_id = _append(
            cursor, epoch_id, invalid_source_id, "COMMISSION", "-1.0015",
            [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "-1.0015")],
            key="venue:income-large-rounding",
        )
        invalid_postings = [
            _posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "1.0015"),
            _posting("STRATEGY", "S3", "COMMISSION", "-1.000"),
            _posting("HOUSE", "HOUSE/ROUNDING", "ROUNDING", "-0.0015"),
        ]
        cursor.execute("SET ROLE accounting_ingest")
        with pytest.raises(Exception, match="below 0.001"):
            cursor.execute(
                "SELECT public.append_strategy_attribution_event(%s,%s,%s,%s::jsonb)",
                (epoch_id, invalid_original_id, "attribution:venue:income-large-rounding", json.dumps(invalid_postings)),
            )
        cursor.execute("RESET ROLE")


def test_live_attribution_compensation_requires_commit_time_state_parity(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, f"attribution-correction-{uuid.uuid4().hex[:8]}")
        source_id = _venue_event(
            cursor, pool_id, epoch_id, "correct-attributed", "COMMISSION", "-2"
        )
        original_id = _append(
            cursor, epoch_id, source_id, "COMMISSION", "-2",
            [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "-2")],
            key="venue:correct-attributed",
        )
        attribution_postings = [
            _posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "2"),
            _posting("STRATEGY", "S3", "COMMISSION", "-2"),
        ]
        cursor.execute("SET ROLE accounting_ingest")
        cursor.execute(
            "SELECT public.append_strategy_attribution_event(%s,%s,%s,%s::jsonb)",
            (epoch_id, original_id, "attribution:correct-attributed", json.dumps(attribution_postings)),
        )
        attribution_id = cursor.fetchone()[0]
        cursor.execute("RESET ROLE")

        root_inverse = [
            _posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "2")
        ]
        connection.autocommit = False
        _append(
            cursor, epoch_id, None, "CORRECTION", "2", root_inverse,
            key="correction:root-too-early", compensates=original_id,
        )
        with pytest.raises(Exception, match="equal effective state"):
            connection.commit()
        connection.rollback()

        attribution_inverse = [
            _posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "-2"),
            _posting("STRATEGY", "S3", "COMMISSION", "2"),
        ]
        inverse_id = _append(
            cursor, epoch_id, None, "CORRECTION", "0", attribution_inverse,
            key="correction:attribution-first", compensates=attribution_id,
        )
        root_correction_id = _append(
            cursor, epoch_id, None, "CORRECTION", "2", root_inverse,
            key="correction:root-second", compensates=original_id,
        )
        connection.commit()
        assert inverse_id != root_correction_id

        _append(
            cursor, epoch_id, None, "CORRECTION", "0", attribution_postings,
            key="correction:restore-attribution-too-early",
            compensates=inverse_id,
        )
        with pytest.raises(Exception, match="equal effective state"):
            connection.commit()
        connection.rollback()

        attribution_restore_id = _append(
            cursor, epoch_id, None, "CORRECTION", "0", attribution_postings,
            key="correction:restore-attribution-paired",
            compensates=inverse_id,
        )
        root_restore_id = _append(
            cursor, epoch_id, None, "CORRECTION", "-2",
            [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "-2")],
            key="correction:restore-root-paired", compensates=root_correction_id,
        )
        connection.commit()
        assert attribution_restore_id != root_restore_id
        connection.autocommit = True

        cursor.execute(
            "SELECT COALESCE(sum(amount),0) FROM accounting_postings "
            "WHERE journal_event_id IN (%s,%s,%s,%s,%s,%s)",
            (
                original_id, attribution_id, inverse_id, root_correction_id,
                attribution_restore_id, root_restore_id,
            ),
        )
        assert cursor.fetchone() == (Decimal("-2.000000000000000000"),)

        # Existing Phase-2 compensation remains valid when no attribution exists.
        source2 = _venue_event(
            cursor, pool_id, epoch_id, "correct-before-attribution", "COMMISSION", "-1"
        )
        original2 = _append(
            cursor, epoch_id, source2, "COMMISSION", "-1",
            [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "-1")],
            key="venue:correct-before-attribution",
        )
        _append(
            cursor, epoch_id, None, "CORRECTION", "1",
            [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "1")],
            key="correction:ordinary-phase2", compensates=original2,
        )
        cursor.execute("SET ROLE accounting_ingest")
        with pytest.raises(Exception, match="already compensated"):
            cursor.execute(
                "SELECT public.append_strategy_attribution_event(%s,%s,%s,%s::jsonb)",
                (
                    epoch_id, original2, "attribution:after-correction",
                    json.dumps([
                        _posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "1"),
                        _posting("STRATEGY", "S3", "COMMISSION", "-1"),
                    ]),
                ),
            )
        cursor.execute("RESET ROLE")


def test_live_strategy_role_records_idempotent_decimal_intent_and_reads_shadow_snapshot(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    call = (
        "SELECT public.record_strategy_entry_intent("
        "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
    )
    intent = (
        "binance_usdtm_futures",
        "S3",
        "request-001",
        "client-order-001",
        "BTCUSDT-PERP.BINANCE",
        "BUY",
        "LONG",
        "TRADER-001",
        Decimal("10.123456789012345678"),
        Decimal("0.001234567890123456"),
        Decimal("12.345678901234567890"),
        Decimal("3"),
        "ISOLATED",
        Decimal("10000.123456789012345678"),
        "strategy_signal",
        "2026-10-28 19:30:00+00",
        "config-sha256",
        "MARKET",
    )
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, "binance_usdtm_futures")
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(call, intent)
        first_id = cursor.fetchone()[0]
        cursor.execute(call, intent)
        assert cursor.fetchone()[0] == first_id
        trailing_zero = list(intent)
        trailing_zero[2] = "request-trailing-zero"
        trailing_zero[3] = "client-order-trailing-zero"
        trailing_zero[8] = Decimal("1.0000000000000000000")
        cursor.execute(call, trailing_zero)
        trailing_zero_id = cursor.fetchone()[0]
        for invalid_value, request_id, error in (
            (
                Decimal("1.0000000000000000001"),
                "request-excess-scale",
                "not exactly representable",
            ),
            (
                Decimal("100000000000000000000"),
                "request-overflow",
                "exceeds NUMERIC",
            ),
        ):
            unrepresentable = list(intent)
            unrepresentable[2] = request_id
            unrepresentable[3] = f"client-order-{request_id}"
            unrepresentable[8] = invalid_value
            for _ in range(2):
                with pytest.raises(Exception, match=error):
                    cursor.execute(call, unrepresentable)
        unknown_evidence = list(intent)
        unknown_evidence[2] = "request-unknown"
        unknown_evidence[3] = "client-order-unknown"
        unknown_evidence[11] = None
        unknown_evidence[12] = None
        cursor.execute(call, unknown_evidence)
        unknown_id = cursor.fetchone()[0]
        half_known = list(unknown_evidence)
        half_known[2] = "request-half-known"
        half_known[3] = "client-order-half-known"
        half_known[11] = Decimal("3")
        with pytest.raises(Exception, match="invalid strategy entry intent evidence"):
            cursor.execute(call, half_known)
        for index, request_id, client_order_id in (
            (5, "request-null-side", "client-order-null-side"),
            (6, "request-null-position-side", "client-order-null-position-side"),
        ):
            missing_side = list(intent)
            missing_side[2] = request_id
            missing_side[3] = client_order_id
            missing_side[index] = None
            with pytest.raises(Exception, match="invalid strategy entry intent evidence"):
                cursor.execute(call, missing_side)
        cursor.execute(
            "SELECT * FROM public.read_strategy_capital_snapshot(%s,%s)",
            ("binance_usdtm_futures", "S3"),
        )
        assert cursor.fetchone() is None
        cursor.execute("RESET ROLE")

        cursor.execute(
            "SELECT request_id,desired_capital,desired_quantity,desired_notional,"
            "requested_leverage,price_evidence FROM order_events WHERE id=%s",
            (first_id,),
        )
        assert cursor.fetchone() == (
            "request-001",
            Decimal("10.123456789012345678"),
            Decimal("0.001234567890123456"),
            Decimal("12.345678901234567890"),
            Decimal("3.000000000000000000"),
            Decimal("10000.123456789012345678"),
        )
        cursor.execute(
            "SELECT desired_capital FROM order_events WHERE id=%s",
            (trailing_zero_id,),
        )
        assert cursor.fetchone() == (Decimal("1.000000000000000000"),)
        cursor.execute(
            "SELECT count(*) FROM order_events "
            "WHERE request_id IN ('request-excess-scale','request-overflow')"
        )
        assert cursor.fetchone() == (0,)
        cursor.execute(
            "SELECT requested_leverage,margin_mode FROM order_events WHERE id=%s",
            (unknown_id,),
        )
        assert cursor.fetchone() == (None, None)
        cursor.execute(
            "INSERT INTO strategy_capital_allocations "
            "(pool_id,epoch_id,pool_key,strategy_id,allocation_pct,"
            "allocation_version,allocation_config_hash,activation_state,"
            "opening_allocation,approved_capital_transfers,actor,audit_identity) "
            "VALUES (%s,%s,%s,'S3',NULL,1,'config-sha256','SHADOW',0,0,"
            "'schema-test',%s)",
            (
                pool_id,
                epoch_id,
                "binance_usdtm_futures",
                f"shadow-S3-{uuid.uuid4().hex}",
            ),
        )
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "SELECT epoch_state,pool_eligibility,allocation_pct,"
            "frozen_allocated_budget FROM public.read_strategy_capital_snapshot(%s,%s)",
            ("binance_usdtm_futures", "S3"),
        )
        assert cursor.fetchone() == (
            "RECONSTRUCTING",
            "RECONSTRUCTING",
            None,
            Decimal("0E-18"),
        )
        cursor.execute("RESET ROLE")

        conflicting = list(intent)
        conflicting[8] = Decimal("11")
        cursor.execute("SET ROLE strategy_user")
        with pytest.raises(Exception, match="replay differs from immutable evidence"):
            cursor.execute(call, conflicting)
        cursor.execute("RESET ROLE")


def test_role_separation_workflow_reapplies_task31_least_privilege() -> None:
    compact = _compact(
        (ROOT / "scripts/role-separation-grants.sql").read_text(encoding="utf-8")
    )
    assert "apply alembic revision 014 first" in compact
    assert "revoke all on strategy_capital_allocations from strategy_user" in compact
    assert "revoke all on strategy_inventory_lots from strategy_user" in compact
    assert "revoke update on order_events from strategy_user" in compact
    assert "grant select on strategy_instrument_claims to strategy_user" in compact
    assert (
        "revoke all on function public.strategy_capital_pnl_summary(text,date,text,boolean) "
        "from public, strategy_user, accounting_coordinator"
    ) in compact
    assert (
        "grant execute on function public.strategy_capital_pnl_summary(text,date,text,boolean) "
        "to accounting_manager, relay_rw"
    ) in compact
    legacy_reset = (
        "public.activate_accounting_reset( uuid,text,text,text,text,timestamptz,"
        "timestamptz,text,text,numeric,text, numeric,numeric,jsonb,jsonb,jsonb,jsonb,jsonb )"
    )
    allocated_reset = legacy_reset[:-2] + ",bigint,text,jsonb )"
    fixed_reset = allocated_reset.replace(
        "public.activate_accounting_reset", "public.activate_fixed_accounting_reset",
    )
    assert f"revoke execute on function {legacy_reset} from accounting_reset_intent" in compact
    assert f"revoke execute on function {allocated_reset} from accounting_reset_intent" in compact
    assert f"grant execute on function {fixed_reset} to accounting_reset_intent" in compact


def test_live_accounting_manager_can_execute_both_projection_modes(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT count(*) FROM public.strategy_capital_pnl_summary(%s,%s,%s,false)",
            ("USDT", None, None),
        )
        assert cursor.fetchone()[0] >= 0
        cursor.execute(
            "SELECT count(*) FROM public.strategy_capital_pnl_summary(%s,%s,%s,true)",
            ("USDT", None, None),
        )
        assert cursor.fetchone()[0] >= 0
        cursor.execute("RESET ROLE")


def test_live_capital_transfer_correction_does_not_rank_as_strategy_loss(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"transfer-correction-{uuid.uuid4().hex[:8]}"
        _, epoch_id = _pool_epoch(cursor, pool_key)
        transfer_id = _append(
            cursor, epoch_id, None, "CAPITAL_TRANSFER", "0",
            [
                _posting("STRATEGY", "S3", "CAPITAL_TRANSFER", "10"),
                _posting("HOUSE", "HOUSE/RESERVE", "CAPITAL_TRANSFER", "-10"),
            ],
            key=f"transfer-{uuid.uuid4().hex}",
        )
        _append(
            cursor, epoch_id, None, "CORRECTION", "0",
            [
                _posting("STRATEGY", "S3", "CAPITAL_TRANSFER", "-10"),
                _posting("HOUSE", "HOUSE/RESERVE", "CAPITAL_TRANSFER", "10"),
            ],
            key=f"transfer-correction-{uuid.uuid4().hex}",
            compensates=transfer_id,
        )
        cursor.execute(
            "SELECT capital_transfers,correction_pnl,loss_contribution,realized_wallet "
            "FROM public.strategy_capital_pnl_summary(%s,%s,%s,true) "
            "WHERE row_kind='STRATEGY' AND strategy_id='S3'",
            ("USDT", None, pool_key),
        )
        assert cursor.fetchone() == (
            Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0")
        )


def test_downgrade_is_empty_or_legacy_only_and_refuses_new_evidence() -> None:
    compact = _compact(_migration())
    assert "refusing downgrade 014: strategy accounting evidence exists" in compact
    for table in TABLES:
        assert f"exists (select 1 from public.{table} limit 1)" in compact
    assert "preserve the schema and use forward operational rollback" in compact


def _legacy_order_values() -> tuple:
    return (
        "SUBMITTED", "TRADER-001", "S3-001", "BTCUSDT-PERP.BINANCE",
        f"O-{uuid.uuid4().hex}", 1_800_000_000_000_000_000,
        1_800_000_000_000_000_001,
    )


def test_live_legacy_order_insert_survives_but_financial_columns_are_guarded(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE strategy_user")
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,ts_event,ts_init) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            _legacy_order_values(),
        )
        event_id = cursor.fetchone()[0]
        with pytest.raises(Exception):
            cursor.execute(
                "UPDATE order_events SET desired_capital=1.25 WHERE id=%s",
                (event_id,),
            )
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT grantee,table_name,privilege_type "
            "FROM information_schema.role_table_grants "
            "WHERE table_schema='public' "
            "AND table_name IN ('strategy_capital_allocations','strategy_inventory_lots') "
            "AND grantee IN ('PUBLIC','strategy_user','accounting_reader') "
            "ORDER BY grantee,table_name,privilege_type"
        )
        assert cursor.fetchall() == [
            ("accounting_reader", "strategy_capital_allocations", "SELECT"),
            ("accounting_reader", "strategy_inventory_lots", "SELECT"),
        ]
        cursor.execute(
            "SELECT privilege_type FROM information_schema.role_table_grants "
            "WHERE table_schema='public' AND table_name='strategy_instrument_claims' "
            "AND grantee='strategy_user' ORDER BY privilege_type"
        )
        assert cursor.fetchall() == [("SELECT",)]
        cursor.execute(
            "SELECT column_name FROM information_schema.column_privileges "
            "WHERE table_schema='public' AND table_name='order_events' "
            "AND grantee='strategy_user' AND privilege_type='INSERT'"
        )
        insert_columns = {row[0] for row in cursor.fetchall()}
        assert "event_type" in insert_columns and "tags" in insert_columns
        assert "request_id" not in insert_columns
        assert "desired_capital" not in insert_columns
        assert "venue_trade_id" not in insert_columns


def test_live_allocations_claim_conflicts_and_populated_downgrade_refusal(
    accounting_journal_pg,  # noqa: F811
) -> None:
    name, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"strategy-014-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _activate_epoch_for_allocations(
            cursor,
            pool_id,
            epoch_id,
            "1000",
            "allocation-main",
            "hash-1",
        )
        common = (pool_id, epoch_id, pool_key)
        intent_values = (
            "ENTRY_INTENT", "TRADER-001", "S3", "BTCUSDT-PERP.BINANCE",
            "ENTRY-001", 1_800_000_000_000_000_000, 1_800_000_000_000_000_001,
            "request-001", pool_id, epoch_id, "LONG", Decimal("100.123456789012345678"),
            Decimal("0.001234567890123456"), Decimal("100.123456789012345678"),
            Decimal("5.000000000000000000"), "ISOLATED",
            Decimal("81123.123456789012345678"), "SIGNED_MARK", "config-hash-1",
        )
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,ts_event,ts_init,"
            "request_id,pool_id,epoch_id,side,position_side,desired_capital,desired_quantity,"
            "desired_notional,requested_leverage,margin_mode,price_evidence,"
            "price_evidence_source,price_evidence_at,intent_config_hash) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'BUY',%s,%s,%s,%s,%s,%s,%s,%s,"
            "clock_timestamp(),%s) RETURNING id,desired_capital::text",
            intent_values,
        )
        intent_id, desired_capital = cursor.fetchone()
        assert desired_capital == "100.123456789012345678"
        with pytest.raises(Exception):
            cursor.execute(
                "INSERT INTO order_events "
                "(event_type,trader_id,strategy_id,instrument_id,client_order_id,ts_event,ts_init,"
                "request_id,pool_id,epoch_id,side,position_side,desired_capital,desired_quantity,"
                "desired_notional,requested_leverage,margin_mode,intent_config_hash) "
                "VALUES ('ENTRY_INTENT','TRADER-001','S3','BTCUSDT-PERP.BINANCE','ENTRY-002',"
                "1,1,'request-001',%s,%s,'BUY','LONG',1,1,1,1,'ISOLATED','config-hash-1')",
                (pool_id, epoch_id),
            )
        with pytest.raises(Exception):
            cursor.execute(
                "INSERT INTO order_events "
                "(event_type,trader_id,strategy_id,instrument_id,client_order_id,ts_event,ts_init,"
                "request_id,pool_id,epoch_id,side,position_side,desired_capital,desired_quantity,"
                "desired_notional,requested_leverage,margin_mode,intent_config_hash) "
                "VALUES ('ENTRY_INTENT','TRADER-001','S3','BTCUSDT-PERP.BINANCE','ENTRY-001',"
                "1,1,'request-002',%s,%s,'BUY','LONG',1,1,1,1,'ISOLATED','config-hash-1')",
                (pool_id, epoch_id),
            )
        with pytest.raises(Exception, match="immutable"):
            cursor.execute(
                "UPDATE order_events SET desired_capital=101 WHERE id=%s",
                (intent_id,),
            )
        for assignment in (
            "event_type='FILLED'",
            "strategy_id='S4'",
            "instrument_id='ETHUSDT-PERP.BINANCE'",
            "client_order_id='ENTRY-REWRITTEN'",
            "side='SELL'",
        ):
            with pytest.raises(Exception, match="immutable"):
                cursor.execute(
                    f"UPDATE order_events SET {assignment} WHERE id=%s",
                    (intent_id,),
                )
        with pytest.raises(Exception, match="immutable"):
            cursor.execute("DELETE FROM order_events WHERE id=%s", (intent_id,))
        cursor.execute(
            "UPDATE order_events SET reason='lifecycle update remains allowed' WHERE id=%s",
            (intent_id,),
        )
        cursor.execute(
            "INSERT INTO order_events "
            "(event_type,trader_id,strategy_id,instrument_id,client_order_id,ts_event,ts_init) "
            "VALUES ('FILLED','TRADER-001','S3','BTCUSDT-PERP.BINANCE','LEGACY-DELETE',1,1) "
            "RETURNING id"
        )
        legacy_event_id = cursor.fetchone()[0]
        cursor.execute("DELETE FROM order_events WHERE id=%s", (legacy_event_id,))
        assert cursor.rowcount == 1

        activation_event_id = _append(
            cursor,
            epoch_id,
            None,
            "OPENING_ALLOCATION",
            "0",
            [
                _posting("STRATEGY", "S3", "OPENING_ALLOCATION", "600"),
                _posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "-600"),
            ],
            key=f"allocation-S3-{uuid.uuid4().hex}",
        )
        cursor.execute(
            "INSERT INTO strategy_capital_allocations "
            "(pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
            "allocation_config_hash,activation_state,opening_allocation,"
            "approved_capital_transfers,activation_journal_event_id,activated_at,actor,"
            "audit_identity) VALUES (%s,%s,%s,'S3',60,1,'hash-1','ACTIVE',600,0,%s,"
            "clock_timestamp(),'operator','audit-1')",
            (*common, activation_event_id),
        )
        with pytest.raises(Exception, match="canonical journal evidence"):
            cursor.execute(
                "INSERT INTO strategy_capital_allocations "
                "(pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
                "allocation_config_hash,activation_state,opening_allocation,"
                "approved_capital_transfers,activation_journal_event_id,activated_at,actor,"
                "audit_identity) VALUES (%s,%s,%s,'S4',40,1,'hash-1','ACTIVE',400,0,%s,"
                "clock_timestamp(),'operator','audit-2')",
                (*common, activation_event_id),
            )
        s5_activation_event_id = _append(
            cursor,
            epoch_id,
            None,
            "OPENING_ALLOCATION",
            "0",
            [
                _posting("STRATEGY", "S5", "OPENING_ALLOCATION", "410"),
                _posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "-410"),
            ],
            key=f"allocation-S5-{uuid.uuid4().hex}",
        )
        with pytest.raises(Exception, match="exceeds 100 percent"):
            cursor.execute(
                "INSERT INTO strategy_capital_allocations "
                "(pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
                "allocation_config_hash,activation_state,opening_allocation,"
                "approved_capital_transfers,activation_journal_event_id,activated_at,actor,"
                "audit_identity) VALUES (%s,%s,%s,'S5',41,1,'hash-1','ACTIVE',410,0,%s,"
                "clock_timestamp(),'operator','audit-4')",
                (*common, s5_activation_event_id),
            )
        s4_40_activation_event_id = _append(
            cursor,
            epoch_id,
            None,
            "OPENING_ALLOCATION",
            "0",
            [
                _posting("STRATEGY", "S4", "OPENING_ALLOCATION", "400"),
                _posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "-400"),
            ],
            key=f"allocation-S4-40-{uuid.uuid4().hex}",
        )
        _append(
            cursor,
            epoch_id,
            None,
            "CAPITAL_TRANSFER",
            "0",
            [
                _posting("STRATEGY", "S4", "CAPITAL_TRANSFER", "10"),
                _posting("HOUSE", "HOUSE/RESERVE", "CAPITAL_TRANSFER", "-10"),
            ],
            key=f"transfer-S4-{uuid.uuid4().hex}",
        )
        with pytest.raises(Exception, match="frozen budget differs"):
            cursor.execute(
                "INSERT INTO strategy_capital_allocations "
                "(pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
                "allocation_config_hash,activation_state,opening_allocation,"
                "approved_capital_transfers,activation_journal_event_id,activated_at,actor,"
                "audit_identity) VALUES (%s,%s,%s,'S4',40,1,'hash-1','ACTIVE',400,11,%s,"
                "clock_timestamp(),'operator','audit-5')",
                (*common, s4_40_activation_event_id),
            )
        cursor.execute(
            "INSERT INTO strategy_capital_allocations "
            "(pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
            "allocation_config_hash,activation_state,opening_allocation,"
            "approved_capital_transfers,activation_journal_event_id,activated_at,actor,"
            "audit_identity) VALUES (%s,%s,%s,'S4',40,1,'hash-1','ACTIVE',400,10,%s,"
            "clock_timestamp(),'operator','audit-6')",
            (*common, s4_40_activation_event_id),
        )
        cursor.execute(
            "SELECT strategy_id,opening_allocation,capital_transfers,"
            "frozen_allocated_budget,realized_wallet,loss_contribution,"
            "loss_contribution_rank,projection_display_ready "
            "FROM public.strategy_capital_pnl_summary(%s,%s,%s,true) "
            "WHERE row_kind='STRATEGY' ORDER BY strategy_id",
            ("USDT", None, common[2]),
        )
        assert cursor.fetchall() == [
            (
                "S3", Decimal("600"), Decimal("0"), Decimal("600"),
                Decimal("600"), Decimal("0"), 1, False,
            ),
            (
                "S4", Decimal("400"), Decimal("10"), Decimal("410"),
                Decimal("410"), Decimal("0"), 1, False,
            ),
            (
                "S5", Decimal("410"), Decimal("0"), None,
                Decimal("410"), Decimal("0"), 1, False,
            ),
        ]
        cursor.execute(
            "SELECT epoch_id,projection_display_ready,projection_unavailable_reason "
            "FROM public.strategy_capital_pnl_summary(%s,%s,%s,true) "
            "WHERE row_kind='POOL_STATUS'",
            ("USDT", None, common[2]),
        )
        assert cursor.fetchone() == (
            epoch_id, False, "operator-approved allocations are missing"
        )
        with pytest.raises(Exception):
            cursor.execute(
                "INSERT INTO strategy_capital_allocations "
                "(pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
                "allocation_config_hash,activation_state,opening_allocation,"
                "approved_capital_transfers,activation_journal_event_id,activated_at,actor,"
                "audit_identity) VALUES (%s,%s,%s,'S3',0,2,'hash-2','ACTIVE',600,0,%s,"
                "clock_timestamp(),'operator','audit-3')",
                (*common, activation_event_id),
            )
        cursor.execute(
            "INSERT INTO strategy_instrument_claims "
            "(strategy_id,instrument_id,account_type,venue,source,active,note,"
            "request_id,pool_key,epoch_id,position_side,venue_position_id,lifecycle_state) "
            "VALUES ('S3','BTCUSDT-PERP.BINANCE','futures','BINANCE','operator',TRUE,'long',"
            "'req-long',%s,%s,'LONG','BTCUSDT-PERP.BINANCE-LONG','ACTIVE')",
            (common[2], epoch_id),
        )
        cursor.execute(
            "INSERT INTO strategy_instrument_claims "
            "(strategy_id,instrument_id,account_type,venue,source,active,note,"
            "request_id,pool_key,epoch_id,position_side,venue_position_id,lifecycle_state) "
            "VALUES ('S4','BTCUSDT-PERP.BINANCE','futures','BINANCE','operator',TRUE,'short',"
            "'req-short',%s,%s,'SHORT','BTCUSDT-PERP.BINANCE-SHORT','ACTIVE')",
            (common[2], epoch_id),
        )
        with pytest.raises(Exception, match="conflicting strategy instrument claim"):
            cursor.execute(
                "INSERT INTO strategy_instrument_claims "
                "(strategy_id,instrument_id,account_type,venue,source,active,note,"
                "request_id,pool_key,epoch_id,position_side,venue_position_id,lifecycle_state) "
                "VALUES ('S7','btcusdt-perp.binance','futures','BINANCE','operator',TRUE,"
                "'case variant','req-case',%s,%s,'LONG',"
                "'btcusdt-perp.binance-LONG','ACTIVE')",
                (common[2].upper(), epoch_id),
            )
        with pytest.raises(Exception, match="conflicting strategy instrument claim"):
            cursor.execute(
                "INSERT INTO strategy_instrument_claims "
                "(strategy_id,instrument_id,account_type,venue,source,active,note,"
                "request_id,pool_key,epoch_id,position_side,venue_position_id,lifecycle_state) "
                "VALUES ('S5','BTCUSDT-PERP.BINANCE','futures','BINANCE','operator',TRUE,'dup',"
                "'req-long-2',%s,%s,'LONG','BTCUSDT-PERP.BINANCE-LONG','ACTIVE')",
                (common[2], epoch_id),
            )
        with pytest.raises(Exception):
            cursor.execute(
                "INSERT INTO strategy_instrument_claims "
                "(strategy_id,instrument_id,account_type,venue,source,active,note,"
                "request_id,pool_key,epoch_id,position_side,venue_position_id,lifecycle_state) "
                "VALUES ('S6','BTCUSDT-PERP.BINANCE','futures','BINANCE','operator',FALSE,"
                "'invalid lifecycle','req-invalid-lifecycle',%s,%s,'LONG',"
                "'BTCUSDT-PERP.BINANCE-LONG','ACTIVE')",
                (common[2], epoch_id),
            )
        cursor.execute(
            "UPDATE strategy_instrument_claims "
            "SET active=FALSE,lifecycle_state='RELEASED',released_at=clock_timestamp() "
            "WHERE request_id='req-short'"
        )
        cursor.execute(
            "SELECT active,lifecycle_state,released_at IS NOT NULL "
            "FROM strategy_instrument_claims WHERE request_id='req-short'"
        )
        assert cursor.fetchone() == (False, "RELEASED", True)
        with pytest.raises(Exception):
            cursor.execute(
                "INSERT INTO strategy_instrument_claims "
                "(strategy_id,instrument_id,account_type,venue,source,active,note,"
                "request_id,pool_key,epoch_id,position_side,venue_position_id,lifecycle_state) "
                "VALUES ('S6','BTCUSDT-PERP.BINANCE','futures','BINANCE','operator',TRUE,"
                "'invalid identity','req-invalid-identity',%s,%s,'LONG',"
                "'ETHUSDT-PERP.BINANCE-LONG','ACTIVE')",
                (common[2], epoch_id),
            )

    downgraded = _manager_alembic(name, "downgrade 013_accounting_transfer_type")
    assert downgraded.returncode != 0
    assert "refusing downgrade 014" in downgraded.stdout + downgraded.stderr
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM strategy_capital_allocations")
        assert cursor.fetchone() == (2,)


def test_live_active_allocation_uses_epoch_baseline_and_rounding_residual(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_key = f"baseline-014-{uuid.uuid4().hex[:8]}"
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _set_allocation_display_authority(cursor, pool_id, epoch_id, "hash")
        common = (pool_id, epoch_id, pool_key)
        bad_event_id = _append(
            cursor,
            epoch_id,
            None,
            "OPENING_ALLOCATION",
            "0",
            [
                _posting("STRATEGY", "S3", "OPENING_ALLOCATION", "599"),
                _posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "-599"),
            ],
            key=f"allocation-bad-{uuid.uuid4().hex}",
        )
        with pytest.raises(Exception, match="baseline"):
            cursor.execute(
                "INSERT INTO strategy_capital_allocations "
                "(pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
                "allocation_config_hash,activation_state,opening_allocation,"
                "approved_capital_transfers,activation_journal_event_id,activated_at,actor,"
                "audit_identity) VALUES (%s,%s,%s,'S3',60,1,'hash','ACTIVE',599,0,%s,"
                "clock_timestamp(),'operator','baseline-null')",
                (*common, bad_event_id),
            )

        _set_epoch_baseline(cursor, pool_id, epoch_id, "1000", "allocation-baseline")
        with pytest.raises(Exception, match="baseline"):
            cursor.execute(
                "INSERT INTO strategy_capital_allocations "
                "(pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
                "allocation_config_hash,activation_state,opening_allocation,"
                "approved_capital_transfers,activation_journal_event_id,activated_at,actor,"
                "audit_identity) VALUES (%s,%s,%s,'S3',60,1,'hash','ACTIVE',599,0,%s,"
                "clock_timestamp(),'operator','baseline-mismatch')",
                (*common, bad_event_id),
            )

        residual_pool_key = f"residual-014-{uuid.uuid4().hex[:8]}"
        residual_pool_id, residual_epoch_id = _pool_epoch(cursor, residual_pool_key)
        _activate_epoch_for_allocations(
            cursor,
            residual_pool_id,
            residual_epoch_id,
            "1000.001",
            "allocation-residual",
            "hash",
        )
        residual_event_id = _append(
            cursor,
            residual_epoch_id,
            None,
            "OPENING_ALLOCATION",
            "0",
            [
                _posting("STRATEGY", "S3", "OPENING_ALLOCATION", "600.000"),
                _posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "-600.0006"),
                _posting("HOUSE", "HOUSE/ROUNDING", "ROUNDING", "0.0006"),
            ],
            key=f"allocation-residual-{uuid.uuid4().hex}",
        )
        cursor.execute(
            "INSERT INTO strategy_capital_allocations "
            "(pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
            "allocation_config_hash,activation_state,opening_allocation,"
            "approved_capital_transfers,activation_journal_event_id,activated_at,actor,"
            "audit_identity) VALUES (%s,%s,%s,'S3',60,1,'hash',"
            "'ACTIVE',600.000,0,%s,clock_timestamp(),'operator','baseline-residual')",
            (residual_pool_id, residual_epoch_id, residual_pool_key, residual_event_id),
        )


def test_live_active_allocation_requires_display_prerequisites(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    pool_key = f"prerequisites-014-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, pool_key)
        _set_epoch_baseline(cursor, pool_id, epoch_id, "1000", "allocation-prerequisites")
        activation_event_id = _append(
            cursor,
            epoch_id,
            None,
            "OPENING_ALLOCATION",
            "0",
            [
                _posting("STRATEGY", "S8", "OPENING_ALLOCATION", "600"),
                _posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "-600"),
            ],
            key=f"allocation-prerequisites-{uuid.uuid4().hex}",
        )

        def insert_active(candidate_pool_key: str, config_hash: str, audit: str) -> None:
            cursor.execute(
                "INSERT INTO strategy_capital_allocations "
                "(pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
                "allocation_config_hash,activation_state,opening_allocation,"
                "approved_capital_transfers,activation_journal_event_id,activated_at,actor,"
                "audit_identity) VALUES (%s,%s,%s,'S8',60,1,%s,'ACTIVE',600,0,%s,"
                "clock_timestamp(),'operator',%s)",
                (
                    pool_id,
                    epoch_id,
                    candidate_pool_key,
                    config_hash,
                    activation_event_id,
                    audit,
                ),
            )

        with pytest.raises(Exception, match="epoch state"):
            insert_active(pool_key, CONFIG_HASH_1, "prereq-reconstructing")

        cursor.execute("UPDATE accounting_epochs SET state='ACTIVE' WHERE id=%s", (epoch_id,))
        with pytest.raises(Exception, match="pool eligibility"):
            insert_active(pool_key, CONFIG_HASH_1, "prereq-ineligible")

        cursor.execute(
            "UPDATE accounting_pools SET eligibility_state='ELIGIBLE' WHERE id=%s",
            (pool_id,),
        )
        with pytest.raises(Exception, match="config hash"):
            insert_active(pool_key, CONFIG_HASH_1, "prereq-null-config")

        cursor.execute(
            "UPDATE accounting_epochs SET allocation_config_hash=%s WHERE id=%s",
            (CONFIG_HASH_1, epoch_id),
        )
        with pytest.raises(Exception, match="pool key"):
            insert_active("wrong-pool-key", CONFIG_HASH_1, "prereq-pool-key")
        with pytest.raises(Exception, match="config hash"):
            insert_active(pool_key, CONFIG_HASH_2, "prereq-config-mismatch")
        insert_active(pool_key, CONFIG_HASH_1, "prereq-valid")


def test_live_claim_conflicts_normalize_pool_and_instrument_case(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        _, epoch_id = _pool_epoch(cursor, f"claim-case-014-{uuid.uuid4().hex[:8]}")
        cursor.execute(
            "INSERT INTO strategy_instrument_claims "
            "(strategy_id,instrument_id,account_type,venue,source,active,note,request_id,"
            "pool_key,epoch_id,position_side,venue_position_id,lifecycle_state) "
            "VALUES ('S3','BTCUSDT-PERP.BINANCE','futures','BINANCE','operator',TRUE,'long',"
            "'case-one','binance_usdtm_futures',%s,'LONG',"
            "'BTCUSDT-PERP.BINANCE-LONG','ACTIVE')",
            (epoch_id,),
        )
        with pytest.raises(Exception, match="conflicting strategy instrument claim"):
            cursor.execute(
                "INSERT INTO strategy_instrument_claims "
                "(strategy_id,instrument_id,account_type,venue,source,active,note,request_id,"
                "pool_key,epoch_id,position_side,venue_position_id,lifecycle_state) "
                "VALUES ('S4','btcusdt-perp.binance','futures','BINANCE','operator',TRUE,"
                "'case variant','case-two','BINANCE_USDTM_FUTURES',%s,'LONG',"
                "'btcusdt-perp.binance-LONG','ACTIVE')",
                (epoch_id,),
            )


def test_live_replay_identity_is_pool_and_instrument_scoped(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, f"replay-014-{uuid.uuid4().hex[:8]}")
        with pytest.raises(Exception):
            _append(
                cursor,
                epoch_id,
                None,
                "DEPOSIT",
                "1",
                [_posting("HOUSE", "HOUSE/AD_HOC", "DEPOSIT", "1")],
                key=f"invalid-house-{uuid.uuid4().hex}",
            )

        def insert_order_event(
            instrument_id: str,
            client_order_id: str,
            pool,
            *,
            venue_order_id: str = "venue-order-1",
            event_epoch=None,
        ) -> None:
            cursor.execute(
                "INSERT INTO order_events "
                "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "venue_order_id,venue_trade_id,pool_id,epoch_id,ts_event,ts_init) "
                "VALUES ('FILLED','TRADER-001','S3',%s,%s,%s,'trade-1',"
                "%s,%s,1,1)",
                (
                    instrument_id,
                    client_order_id,
                    venue_order_id,
                    pool,
                    event_epoch if event_epoch is not None else (epoch_id if pool else None),
                ),
            )

        insert_order_event("BTCUSDT-PERP.BINANCE", "ORDER-1", pool_id)
        insert_order_event("ETHUSDT-PERP.BINANCE", "ORDER-2", pool_id)
        with pytest.raises(Exception):
            insert_order_event(
                "BTCUSDT-PERP.BINANCE",
                "ORDER-3",
                pool_id,
                venue_order_id="conflicting-order-for-trade-1",
            )
        with pytest.raises(Exception):
            insert_order_event("SOLUSDT-PERP.BINANCE", "ORDER-4", None)
        with pytest.raises(Exception):
            cursor.execute(
                "INSERT INTO order_events "
                "(event_type,trader_id,strategy_id,instrument_id,client_order_id,"
                "venue_event_id,pool_id,epoch_id,ts_event,ts_init) "
                "VALUES ('FILLED','TRADER-001','S3','ADAUSDT-PERP.BINANCE','ORDER-EVENT',"
                "'event-without-order',%s,%s,1,1)",
                (pool_id, epoch_id),
            )
        _other_pool_id, other_epoch_id = _pool_epoch(
            cursor,
            f"replay-other-014-{uuid.uuid4().hex[:8]}",
        )
        with pytest.raises(Exception):
            insert_order_event(
                "SOLUSDT-PERP.BINANCE",
                "ORDER-5",
                pool_id,
                event_epoch=other_epoch_id,
            )

        spot_pool_id, spot_epoch_id = _pool_epoch(
            cursor,
            f"lot-014-{uuid.uuid4().hex[:8]}",
            kind="SPOT",
        )

        def insert_lot(
            instrument_id: str,
            client_order_id: str,
            *,
            venue_order_id: str = "venue-order-1",
        ) -> None:
            cursor.execute(
                "INSERT INTO strategy_inventory_lots "
                "(pool_id,epoch_id,strategy_id,instrument_id,asset,base_quantity,cost_amount,"
                "cost_currency,remaining_base_quantity,fee_amount,client_order_id,venue_order_id,"
                "trade_id,acquired_at) VALUES (%s,%s,'S3',%s,'BTC',1,100,'USDT',1,0,%s,"
                "%s,'trade-1',clock_timestamp())",
                (
                    spot_pool_id,
                    spot_epoch_id,
                    instrument_id,
                    client_order_id,
                    venue_order_id,
                ),
            )

        insert_lot("BTCUSDT.BINANCE", "LOT-1")
        insert_lot("ETHUSDT.BINANCE", "LOT-2")
        with pytest.raises(Exception):
            insert_lot(
                "BTCUSDT.BINANCE",
                "LOT-3",
                venue_order_id="conflicting-order-for-trade-1",
            )


def test_live_empty_downgrade_restores_legacy_contract_and_reupgrade(
    accounting_journal_pg,  # noqa: F811
) -> None:
    name, connection = accounting_journal_pg
    strategy_id = f"legacy-downgrade-{uuid.uuid4().hex[:8]}"
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO strategies(id,display_name,status,initial_equity) "
            "VALUES (%s,'Legacy downgrade parity','offline',123.5)",
            (strategy_id,),
        )
        cursor.execute(
            "INSERT INTO equity_snapshots(strategy_id,ts_ns,equity,open_pnl) "
            "VALUES (%s,1,122.25,-1.25)",
            (strategy_id,),
        )
        cursor.execute(
            "SELECT * FROM public.strategy_capital_pnl_summary(%s,%s,%s,false) "
            "WHERE strategy_id=%s",
            ("USDT", None, None, strategy_id),
        )
        before_downgrade = cursor.fetchone()[:24]
    downgraded = _manager_alembic(name, "downgrade 013_accounting_transfer_type")
    assert downgraded.returncode == 0, downgraded.stdout + downgraded.stderr
    with connection.cursor() as cursor:
        cursor.execute("SELECT version_num FROM alembic_version")
        assert cursor.fetchone() == ("013_accounting_transfer_type",)
        cursor.execute(
            "SELECT to_regclass('public.strategy_capital_allocations'), "
            "to_regclass('public.strategy_inventory_lots')"
        )
        assert cursor.fetchone() == (None, None)
        cursor.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name='strategy_instrument_claims' "
            "AND column_name IN ('claim_id','position_side','venue_position_id')"
        )
        assert cursor.fetchall() == []
        cursor.execute(
            "SELECT * FROM public.strategy_capital_pnl_summary(%s,%s) "
            "WHERE strategy_id=%s",
            ("USDT", None, strategy_id),
        )
        after_downgrade = cursor.fetchone()
        # Revision 015's four-argument scoped branch preserves the revision 014
        # economics while identifying live-trade values as strategy-owned.
        # Downgrade restores revision 013's frozen two-argument function,
        # including its older equity fallback and provenance label.
        assert before_downgrade[7] == Decimal("0")
        assert before_downgrade[8] == Decimal("0")
        assert before_downgrade[12] == Decimal("123.50000000")
        assert before_downgrade[13] == Decimal("123.50000000")
        assert before_downgrade[21] == "live_trades_strategy_owned"
        assert after_downgrade[7] == Decimal("-1.25000000")
        assert after_downgrade[8] == Decimal("-1.25000000")
        assert after_downgrade[12] == Decimal("122.25000000")
        assert after_downgrade[13] == Decimal("123.50000000")
        assert after_downgrade[21] == "capital_summary_db_function:equity_snapshot_open_pnl"
        for index in set(range(24)) - {7, 8, 12, 21}:
            assert after_downgrade[index] == before_downgrade[index]

    upgraded = _manager_alembic(name, "upgrade head")
    assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr
    with connection.cursor() as cursor:
        cursor.execute("SELECT version_num FROM alembic_version")
        assert cursor.fetchone() == ("019_accounting_source_settlement",)
        cursor.execute(
            "SELECT * FROM public.strategy_capital_pnl_summary(%s,%s,%s,false) "
            "WHERE strategy_id=%s",
            ("USDT", None, None, strategy_id),
        )
        after_reupgrade = cursor.fetchone()[:24]
        assert after_reupgrade == before_downgrade
        assert after_reupgrade[21] == "live_trades_strategy_owned"


def test_live_upgrade_maps_legacy_claim_to_both_wildcard_without_losing_audit_fields() -> None:
    with _database_at_accounting_observation("014-legacy-claim") as (
        name,
        connection,
        _epoch_id,
    ):
        upgraded_013 = _manager_alembic(
            name,
            "upgrade 013_accounting_transfer_type",
            risk_timezone="UTC",
        )
        assert upgraded_013.returncode == 0, upgraded_013.stdout + upgraded_013.stderr
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO strategy_instrument_claims "
                "(strategy_id,instrument_id,account_type,venue,source,active,updated_at,note) "
                "VALUES ('S3','ETHUSDT-PERP.BINANCE','futures','BINANCE','operator',TRUE,"
                "'2026-10-20 01:02:03+00','preserve-me')"
            )

        upgraded_014 = _manager_alembic(name, "upgrade head")
        assert upgraded_014.returncode == 0, upgraded_014.stdout + upgraded_014.stderr
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT strategy_id,instrument_id,source,active,note,pool_key,position_side,"
                "venue_position_id,request_id,created_at=updated_at "
                "FROM strategy_instrument_claims"
            )
            assert cursor.fetchone() == (
                "S3",
                "ETHUSDT-PERP.BINANCE",
                "operator",
                True,
                "preserve-me",
                "binance_usdtm_futures",
                "BOTH",
                None,
                "legacy:S3:ETHUSDT-PERP.BINANCE",
                True,
            )


def test_live_upgrade_backfills_pre014_spot_sibling_source_evidence() -> None:
    with _database_at_accounting_observation("014-spot-sibling") as (
        name,
        connection,
        _epoch_id,
    ):
        upgraded_013 = _manager_alembic(
            name, "upgrade 013_accounting_transfer_type", risk_timezone="Asia/Dubai",
        )
        assert upgraded_013.returncode == 0, upgraded_013.stdout + upgraded_013.stderr
        with connection.cursor() as cursor:
            pool_id, epoch_id = _pool_epoch(
                cursor, "pre014-spot-sibling", kind="SPOT",
            )
            source_id = _venue_event(
                cursor, pool_id, epoch_id, "pre014-spot", "SPOT_TRADE", "1",
            )
            _append(
                cursor, epoch_id, source_id, "UNATTRIBUTED", "1",
                [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "UNATTRIBUTED", "1")],
                key="venue:pre014-spot:base",
            )
            sibling_id = _append(
                cursor, epoch_id, None, "COMMISSION", "-0.1",
                [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "-0.1")],
                key="venue:pre014-spot:fee_value",
            )

        upgraded_014 = _manager_alembic(name, "upgrade head")
        assert upgraded_014.returncode == 0, upgraded_014.stdout + upgraded_014.stderr
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT source_event_id,source_evidence_event_id "
                "FROM accounting_journal_events WHERE id=%s",
                (sibling_id,),
            )
            assert cursor.fetchone() == (None, source_id)


def test_live_upgrade_rejects_pre014_spot_sibling_without_exact_source() -> None:
    with _database_at_accounting_observation("014-orphan-sibling") as (
        name,
        connection,
        _epoch_id,
    ):
        upgraded_013 = _manager_alembic(
            name, "upgrade 013_accounting_transfer_type", risk_timezone="Asia/Dubai",
        )
        assert upgraded_013.returncode == 0, upgraded_013.stdout + upgraded_013.stderr
        with connection.cursor() as cursor:
            _pool_id, epoch_id = _pool_epoch(
                cursor, "pre014-orphan-sibling", kind="SPOT",
            )
            _append(
                cursor, epoch_id, None, "COMMISSION", "-0.1",
                [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "COMMISSION", "-0.1")],
                key="venue:missing-spot-source:fee_value",
            )
        upgraded_014 = _manager_alembic(name, "upgrade head")
        assert upgraded_014.returncode != 0
        assert "ambiguous pre-014 Spot journal sibling source evidence" in (
            upgraded_014.stdout + upgraded_014.stderr
        )
