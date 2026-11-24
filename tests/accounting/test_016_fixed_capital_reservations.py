"""Revision-016 fixed-capital and reservation schema contracts."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import re
import uuid

import pytest

from tests.accounting.test_012_accounting_journal import (
    _manager_alembic,
    _pool_epoch,
    _reconcile,
    _snapshot,
    accounting_journal_pg,  # noqa: F401
)
from tests.accounting.test_capital_transfers_atomic import _fixed_allocation
from tests.accounting.test_015_nui_pnl_misattribution import (
    INIT_55,
    INIT_55_HASH,
    REVISION_014,
    REVISION_014_HASH,
    REVISION_015_COLUMNS,
    _git_blob_hash,
    _insert_closed,
    _insert_core,
    _insert_strategy,
    _projection,
)


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "alembic/versions/016_fixed_capital_reservations.py"
LIFECYCLE_IDENTITY_INDEX = "idx_capital_reservations_lifecycle_identity"


def _source() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _compact() -> str:
    return re.sub(r"\s+", " ", _source()).lower()


def _assert_lifecycle_identity_index(cursor) -> None:
    cursor.execute(
        "SELECT index_meta.indisunique,index_meta.indpred IS NULL,"
        "array_agg(attribute.attname ORDER BY index_key.ordinality) "
        "FROM pg_catalog.pg_class index_relation "
        "JOIN pg_catalog.pg_namespace index_namespace "
        "ON index_namespace.oid=index_relation.relnamespace "
        "JOIN pg_catalog.pg_index index_meta "
        "ON index_meta.indexrelid=index_relation.oid "
        "JOIN pg_catalog.pg_class table_relation "
        "ON table_relation.oid=index_meta.indrelid "
        "CROSS JOIN LATERAL unnest(index_meta.indkey) WITH ORDINALITY "
        "AS index_key(attnum,ordinality) "
        "JOIN pg_catalog.pg_attribute attribute "
        "ON attribute.attrelid=table_relation.oid "
        "AND attribute.attnum=index_key.attnum "
        "WHERE index_namespace.nspname='public' "
        "AND table_relation.relname='capital_reservations' "
        "AND index_relation.relname=%s "
        "GROUP BY index_meta.indisunique,index_meta.indpred",
        (LIFECYCLE_IDENTITY_INDEX,),
    )
    assert cursor.fetchone() == (
        False, True, ["instrument_id", "client_order_id"],
    )

    cursor.execute("SET enable_seqscan=off")
    try:
        cursor.execute(
            "EXPLAIN (FORMAT TEXT,COSTS OFF) "
            "SELECT 1 FROM public.capital_reservations "
            "WHERE instrument_id=%s AND client_order_id=%s",
            ("INDEX-PROBE.BINANCE", "index-probe-client"),
        )
        plan = "\n".join(row[0] for row in cursor.fetchall())
    finally:
        cursor.execute("RESET enable_seqscan")
    assert LIFECYCLE_IDENTITY_INDEX in plan


def test_revision_016_chains_from_current_nui_projection_revision() -> None:
    source = _source()
    assert 'revision = "016_fixed_capital_reservations"' in source
    assert 'down_revision = "015_fix_nui_pnl_misattribution"' in source
    assert "015_fix_strategy_pnl_provenance" not in source


def test_revision_016_normalizes_only_legacy_binance_pool_keys_in_place(
    accounting_journal_pg,  # noqa: F811
) -> None:
    name, connection = accounting_journal_pg
    downgraded = _manager_alembic(
        name, "downgrade 015_fix_nui_pnl_misattribution"
    )
    assert downgraded.returncode == 0, downgraded.stdout + downgraded.stderr

    with connection.cursor() as cursor:
        futures_pool_id, futures_epoch_id = _pool_epoch(
            cursor, "binance-futures-usdt", "FUTURES"
        )
        spot_pool_id, spot_epoch_id = _pool_epoch(
            cursor, "binance-spot-usdt", "SPOT"
        )

    upgraded = _manager_alembic(name, "upgrade 016_fixed_capital_reservations")
    assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id,pool_key FROM public.accounting_pools "
            "WHERE id IN (%s,%s) ORDER BY pool_key COLLATE \"C\"",
            (futures_pool_id, spot_pool_id),
        )
        assert cursor.fetchall() == [
            (spot_pool_id, "binance_spot"),
            (futures_pool_id, "binance_usdtm_futures"),
        ]
        cursor.execute(
            "SELECT id,pool_id FROM public.accounting_epochs "
            "WHERE id IN (%s,%s) ORDER BY id",
            (futures_epoch_id, spot_epoch_id),
        )
        assert set(cursor.fetchall()) == {
            (futures_epoch_id, futures_pool_id),
            (spot_epoch_id, spot_pool_id),
        }
        with pytest.raises(Exception) as raised:
            cursor.execute(
                "UPDATE public.accounting_pools SET pool_key='other' WHERE id=%s",
                (futures_pool_id,),
            )
        assert getattr(raised.value, "pgcode", None) == "55000"


def test_manager_reservation_health_is_bounded_execute_only_projection() -> None:
    compact = _compact()
    assert "create or replace function public.read_capital_reservation_health" in compact
    health = compact.split(
        "create or replace function public.read_capital_reservation_health", 1
    )[1].split("alter function public.read_capital_reservation_health", 1)[0]
    assert "security definer" in health
    assert "set search_path = pg_catalog, public, pg_temp" in health
    for field in (
        "opening_allocation",
        "net_transfers",
        "net_contributed_capital",
        "trading_contribution",
        "realized_wallet",
        "downside_unrealized_pnl",
        "held",
        "committed",
        "max_deployable",
        "source_fresh_at",
        "block_reason",
        "orphan_recovery_candidate",
    ):
        assert field in health
    assert (
        "grant execute on function public.read_capital_reservation_health(uuid) "
        "to accounting_manager" in compact
    )
    assert "from pg_catalog.pg_roles where rolname='relay_rw'" in compact
    assert (
        "grant execute on function public.read_capital_reservation_health(uuid) "
        "to relay_rw" in compact
    )
    assert "grant select on public.capital_reservations to accounting_manager" not in compact
    assert "grant select on capital_reservations to accounting_manager" not in compact
    manager_health = compact.split(
        "create or replace function public.read_accounting_manager_health()", 1
    )[1].split("alter function public.read_accounting_manager_health()", 1)[0]
    assert "where pool.pool_kind = 'futures'" not in manager_health
    assert "order by pool.updated_at desc limit 1" not in manager_health
    assert "order by pool.pool_key collate \"c\"" in manager_health


def test_manager_reservation_health_blocks_every_degraded_authority_input() -> None:
    compact = _compact()
    health = compact.split(
        "create or replace function public.read_capital_reservation_health", 1
    )[1].split("alter function public.read_capital_reservation_health", 1)[0]
    for reason in (
        "accounting epoch is not active",
        "accounting pool is not eligible",
        "active fixed allocation authority is missing",
        "capital risk policy evidence is missing or invalid",
        "frozen strategy capital policy is missing or invalid",
        "fresh entry-authorizing reconciliation is missing",
        "reconciliation is not healthy",
        "authoritative balance snapshot is stale or incomplete",
        "reconciliation source timestamp is missing",
        "authoritative balance source timestamp is missing",
        "reconciliation source timestamp does not match snapshot",
        "authoritative balance snapshot is stale",
        "authoritative balance source event is stale",
        "authoritative balance snapshot timestamp is in the future",
        "authoritative balance source event timestamp is in the future",
        "house reserve floor is missing or invalid",
        "house reserve is below required floor",
        "max deployable is unavailable",
        "capital strategy health is unavailable",
    ):
        assert reason in health
    for condition in (
        "pe.epoch_state is distinct from 'active'",
        "pe.eligibility_state is distinct from 'eligible'",
        "a.activation_state='active'",
        "a.allocation_basis is distinct from 'fixed_amount'",
        "a.frozen_safety_buffer_pct is null",
        "a.capital_policy_hash !~ '^[0-9a-f]{64}$'",
        "not coalesce(lr.entry_authorization_enabled,false)",
        "jsonb_object_keys(pe.tie_out_evidence->'capital_risk_policy')",
        "lr.status is distinct from 'healthy'",
        "v.id is null or v.freshness_state is distinct from 'fresh'",
        "lr.source_fresh_at is null",
        "v.fetched_at is null or v.source_event_time is null",
        "lr.source_fresh_at is distinct from v.fetched_at",
        "v.fetched_at<clock_timestamp()-interval '30 seconds'",
        "v.source_event_time<clock_timestamp()-interval '30 seconds'",
        "v.fetched_at>clock_timestamp()+interval '1 second'",
        "v.source_event_time>clock_timestamp()+interval '1 second'",
        "is not true then 'house reserve floor is missing or invalid'",
        "h.house_balance<(pe.tie_out_evidence",
        "else v.spot_free end) is null",
    ):
        assert condition in health
    assert "where s.block_reason is not null" in health
    assert "or s.max_deployable is null" in health


def test_orphan_recovery_and_health_share_bounded_authority_gate() -> None:
    compact = _compact()
    helper_name = "public._capital_reservation_recovery_authority"
    assert f"create or replace function {helper_name}" in compact
    helper = compact.split(
        f"create or replace function {helper_name}", 1
    )[1].split(f"alter function {helper_name}", 1)[0]
    for condition in (
        "epoch.state is distinct from 'active'",
        "pool.eligibility_state is distinct from 'eligible'",
        "alloc.activation_state is distinct from 'active'",
        "alloc.allocation_basis is distinct from 'fixed_amount'",
        "fresh.status is distinct from 'healthy'",
        "not coalesce(fresh.entry_authorization_enabled,false)",
        "jsonb_object_keys(policy)",
        "alloc.frozen_safety_buffer_pct is null",
        "alloc.capital_policy_hash !~ '^[0-9a-f]{64}$'",
        "snapshot.freshness_state is distinct from 'fresh'",
        "fresh.source_fresh_at is distinct from snapshot.fetched_at",
        "snapshot.fetched_at<clock_timestamp()-interval '30 seconds'",
        "snapshot.source_event_time<clock_timestamp()-interval '30 seconds'",
        "snapshot.fetched_at>clock_timestamp()+interval '1 second'",
        "snapshot.source_event_time>clock_timestamp()+interval '1 second'",
        "house_balance<house_reserve_floor",
        "house_balance<0",
    ):
        assert condition in helper
    recovery = compact.split(
        "create or replace function public.recover_orphaned_capital_reservation", 1
    )[1].split(
        "alter function public.recover_orphaned_capital_reservation", 1
    )[0]
    health = compact.split(
        "create or replace function public.read_capital_reservation_health", 1
    )[1].split("alter function public.read_capital_reservation_health", 1)[0]
    assert "authority:=public._capital_reservation_recovery_authority" in recovery
    assert "bounded capital reservation authority is unavailable" in recovery
    assert "public._capital_reservation_recovery_authority" in health


def test_orphan_recovery_serializes_every_authority_writer_before_claim_rows() -> None:
    compact = _compact()
    assert (
        "create trigger trg_lock_reconciliation_pool_epoch before insert or update "
        "on public.account_reconciliation_runs"
    ) in compact
    recovery = compact.split(
        "create or replace function public.recover_orphaned_capital_reservation", 1
    )[1].split(
        "alter function public.recover_orphaned_capital_reservation", 1
    )[0]
    advisory = recovery.index("lock_accounting_pool_epoch")
    pool_row = recovery.index(
        "from public.accounting_pools where id=r.pool_id for update"
    )
    epoch_row = recovery.index(
        "from public.accounting_epochs where id=r.epoch_id and pool_id=r.pool_id "
        "for update"
    )
    claim_row = recovery.index(
        "from public.strategy_instrument_claims where claim_id=r.claim_id for update"
    )
    assert advisory < pool_row < epoch_row < claim_row
    assert (
        "drop trigger trg_lock_reconciliation_pool_epoch "
        "on public.account_reconciliation_runs"
    ) in compact


def test_present_reservation_health_blocks_when_max_deployable_is_unavailable(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(
            cursor, f"health-degraded-{uuid.uuid4().hex[:8]}",
        )
        _fixed_allocation(cursor, pool_id, epoch_id)
        fresh_at = datetime.now(timezone.utc).isoformat()
        cursor.execute(
            "INSERT INTO venue_account_snapshots("
            "pool_id,epoch_id,source_endpoint,source_event_time,fetched_at,"
            "coordinator_revision,raw_payload_hash,account_mode,position_mode,"
            "freshness_state,asset,wallet_balance,total_margin_balance,"
            "total_unrealized_profit,available_balance,raw_payload) VALUES("
            "%s,%s,'schema-test',%s,%s,'schema-test',%s,"
            "'SINGLE_ASSET','HEDGE','FRESH','USDT',500,500,0,NULL,'{}') "
            "RETURNING id",
            (
                pool_id, epoch_id, fresh_at, fresh_at,
                f"snapshot-health-degraded-{uuid.uuid4().hex}",
            ),
        )
        snapshot_id = cursor.fetchone()[0]
        _reconcile(
            cursor, epoch_id, snapshot_id,
            expected="500", observed="500", source_fresh_at=fresh_at,
        )
        cursor.execute(
            "SELECT public.read_capital_reservation_health(%s)",
            (pool_id,),
        )
        health = cursor.fetchone()[0]

    assert health["strategies"]
    assert health["block_reason"] == "max deployable is unavailable"
    assert health["strategies"][0]["block_reason"] == "max deployable is unavailable"
    assert health["strategies"][0]["max_deployable"] is None


@pytest.mark.parametrize(
    ("scenario", "expected_reason"),
    (
        ("inactive_epoch", "accounting epoch is not ACTIVE"),
        ("ineligible_pool", "accounting pool is not ELIGIBLE"),
        ("shadow_allocation", "active fixed allocation authority is missing"),
        ("entry_authorization_disabled", "fresh entry-authorizing reconciliation is missing"),
        ("invalid_policy", "capital risk policy evidence is missing or invalid"),
        ("insufficient_house", "HOUSE reserve is below required floor"),
    ),
)
def test_reservation_health_requires_the_same_fixed_capital_authority(
    accounting_journal_pg, scenario, expected_reason,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(
            cursor, f"health-authority-{scenario}-{uuid.uuid4().hex[:8]}",
        )
        _fixed_allocation(
            cursor, pool_id, epoch_id,
            activation_state="SHADOW" if scenario == "shadow_allocation" else "ACTIVE",
        )
        fresh_at = datetime.now(timezone.utc).isoformat()
        snapshot_id = _snapshot(
            cursor, pool_id, epoch_id, f"health-authority-{scenario}",
            wallet="500", fetched_at=fresh_at,
        )
        _reconcile(
            cursor, epoch_id, snapshot_id,
            expected="500", observed="500", source_fresh_at=fresh_at,
            entry_authorization=scenario != "entry_authorization_disabled",
        )
        if scenario == "inactive_epoch":
            cursor.execute(
                "UPDATE accounting_epochs SET state='BLOCKED' WHERE id=%s",
                (epoch_id,),
            )
        elif scenario == "ineligible_pool":
            cursor.execute(
                "UPDATE accounting_pools SET eligibility_state='STALE' WHERE id=%s",
                (pool_id,),
            )
        elif scenario == "invalid_policy":
            cursor.execute(
                "UPDATE accounting_epochs SET tie_out_evidence="
                "jsonb_set(tie_out_evidence,'{capital_risk_policy}',"
                "'{\"house_reserve_floor\":\"0.000\"}'::jsonb) WHERE id=%s",
                (epoch_id,),
            )
        elif scenario == "insufficient_house":
            cursor.execute(
                "UPDATE accounting_epochs SET tie_out_evidence="
                "jsonb_set(tie_out_evidence,'{capital_risk_policy,house_reserve_floor}',"
                "'\"450.000\"'::jsonb) WHERE id=%s",
                (epoch_id,),
            )
        cursor.execute(
            "SELECT public.read_capital_reservation_health(%s)",
            (pool_id,),
        )
        health = cursor.fetchone()[0]

    assert health["block_reason"] == expected_reason
    if scenario == "shadow_allocation":
        assert health["strategies"] == []
    else:
        assert health["strategies"]
        assert health["strategies"][0]["block_reason"] == expected_reason
        assert health["strategies"][0]["max_deployable"] is None


def test_manager_orphan_recovery_is_pool_bound_actor_bound_and_audited() -> None:
    compact = _compact()
    signature = "recover_orphaned_capital_reservation(uuid,uuid,text,text)"
    recovery = compact.split(
        "create or replace function public.recover_orphaned_capital_reservation", 1
    )[1].split("alter function public.recover_orphaned_capital_reservation", 1)[0]
    assert "p_pool_id uuid" in recovery
    assert "p_operator_identity text" in recovery
    assert "r.pool_id is distinct from p_pool_id" in recovery
    assert "from public.order_events terminal" in recovery
    assert "from public.order_events fill" in recovery
    assert "_capital_reservation_reconciliation_proof(p_reservation_id)" in recovery
    proof_check = recovery.index("_capital_reservation_reconciliation_proof")
    assert recovery.index("order by linked_order.id for update") < proof_check
    assert proof_check < recovery.index("update public.capital_reservations")
    for marker in (
        "proof->>'fresh'",
        "proof->>'finalization_ready'",
        "proof->>'no_fill_terminal'",
        "proof->>'open_order'",
        "proof->>'filled_order'",
    ):
        assert marker in recovery
    assert "insert into public.nui_audit_log" in recovery
    assert "reservation_orphan_recovered" in recovery
    assert f"alter function public.{signature}" in compact
    assert f"grant execute on function public.{signature} to accounting_manager" in compact
    grant = compact.split(f"grant execute on function public.{signature}", 1)[1].split(";", 1)[0]
    assert "relay_rw" not in grant


def test_signed_reconciliation_proof_rejects_malformed_required_collections() -> None:
    compact = _compact()
    proof = compact.split(
        "create or replace function public._capital_reservation_reconciliation_proof", 1
    )[1].split(
        "alter function public._capital_reservation_reconciliation_proof", 1
    )[0]
    for condition in (
        "jsonb_typeof(snapshot.raw_payload->'open_orders')='array'",
        "pool.pool_kind<>'futures' or jsonb_typeof(snapshot.raw_payload->'positions')='array'",
        "(r.reservation_asset=pool.asset and not (r.order_class='entry_increase' and r.side='buy')) or jsonb_typeof(snapshot.raw_payload->'inventory')='array'",
    ):
        assert condition in proof
    assert "'collections_valid',collections_valid" in proof
    assert (
        "case when jsonb_typeof(snapshot.raw_payload->'open_orders')='array'"
        not in proof
    )
    assert (
        "case when jsonb_typeof(snapshot.raw_payload->'positions')='array'"
        not in proof
    )
    assert (
        "case when jsonb_typeof(snapshot.raw_payload->'inventory')='array'"
        not in proof
    )
    # Signed arrays are account-wide evidence.  Every row in a required array
    # must satisfy the persisted normalized schema; an ambiguous extra row is
    # not safely unrelated evidence.
    assert "signed_rows_valid boolean:=false" in proof
    assert "jsonb_typeof(evidence) is distinct from 'object'" in proof
    for marker in (
        "evidence?'client_order_id'",
        "evidence?'clientorderid'",
        "evidence?'venue_order_id'",
        "evidence?'orderid'",
        "evidence?'position_side'",
        "evidence?'positionside'",
        "evidence?'quantity'",
        "evidence?'positionamt'",
        "evidence?'asset'",
        "evidence?'free'",
        "evidence?'locked'",
        "and signed_rows_valid",
        "'signed_rows_valid',signed_rows_valid",
    ):
        assert marker in proof


def test_capital_adjustment_preview_contains_complete_economic_vector() -> None:
    compact = _compact()
    preview = compact.split(
        "create or replace function public.create_capital_adjustment_preview", 1
    )[1].split("alter function public.create_capital_adjustment_preview", 1)[0]
    for field in (
        "opening_allocation",
        "net_transfers",
        "net_contributed_capital",
        "trading_contribution",
        "current_realized_wallet",
        "requested_target",
        "computed_delta",
        "resulting_house",
        "free_capital_check",
    ):
        assert field in preview
    assert "'operator_identity',p_operator_identity" in preview


def test_empty_downgrade_restores_exact_015_unknown_semantics_then_reupgrades(
    request,
) -> None:
    name, connection = request.getfixturevalue("accounting_journal_pg")
    immutable_hashes = (
        _git_blob_hash(REVISION_014),
        _git_blob_hash(INIT_55),
    )
    assert immutable_hashes == (REVISION_014_HASH, INIT_55_HASH)

    downgraded = _manager_alembic(
        name,
        "downgrade 015_fix_nui_pnl_misattribution",
        risk_timezone="UTC",
    )
    assert downgraded.returncode == 0, downgraded.stdout + downgraded.stderr
    try:
        strategy_id = f"downgrade-016-{uuid.uuid4().hex[:8]}"
        with connection.cursor() as cursor:
            cursor.execute("SELECT version_num FROM alembic_version")
            assert cursor.fetchone() == ("015_fix_nui_pnl_misattribution",)
            cursor.execute(
                "SELECT to_regprocedure("
                "'public.complete_symbol_risk_configuration(uuid,bigint,text,text,text,numeric,text,timestamptz)')"
            )
            assert cursor.fetchone() == (None,)
            _insert_strategy(cursor, strategy_id)
            _insert_closed(cursor, strategy_id, realized="12.34567890")
            _insert_closed(cursor, strategy_id, realized=None)
            _insert_core(
                cursor,
                strategy_id,
                realized="999",
                source="nt_core_reconciled_portfolio_unscoped",
            )
            row = _projection(cursor, strategy_id)
            assert tuple(row) == REVISION_015_COLUMNS
            assert row["trade_realized_pnl"] == Decimal("12.34567890")
            assert row["closed_verified_count"] == 1
            assert row["closed_unknown_count"] == 1
            assert row["realized_pnl"] is None
            assert row["net_pnl"] is None
            assert row["diagnostic_core_realized_pnl"] == Decimal(
                "999.000000000000"
            )
            assert row["accounting_source"] == "live_trades_strategy_owned"
            assert row["coverage_status"] == "INCOMPLETE"
    finally:
        reupgraded = _manager_alembic(
            name,
            "upgrade 016_fixed_capital_reservations",
            risk_timezone="UTC",
        )
        assert reupgraded.returncode == 0, reupgraded.stdout + reupgraded.stderr

    with connection.cursor() as cursor:
        cursor.execute("SELECT version_num FROM alembic_version")
        assert cursor.fetchone() == ("016_fixed_capital_reservations",)
        cursor.execute(
            "SELECT to_regprocedure("
            "'public.complete_symbol_risk_configuration(uuid,bigint,text,text,text,numeric,text,timestamptz)')"
        )
        assert cursor.fetchone()[0] is not None
        _assert_lifecycle_identity_index(cursor)
    assert (_git_blob_hash(REVISION_014), _git_blob_hash(INIT_55)) == immutable_hashes


def test_revision_016_is_additive_and_creates_only_phase4_tables():
    source = _source()
    assert 'revision = "016_fixed_capital_reservations"' in source
    assert 'down_revision = "015_fix_nui_pnl_misattribution"' in source
    assert set(re.findall(r'op\.create_table\(\s*"([^"]+)"', source)) == {
        "capital_reservations",
        "symbol_risk_configuration_leases",
        "strategy_entry_authority_evidence",
    }
    assert "strategy_capital_accounts" not in source


def test_fixed_allocation_branch_and_adjustment_control_are_exact_and_versioned():
    compact = _compact()
    for marker in (
        "allocation_basis", "percentage_legacy", "fixed_amount",
        "capital_adjustment_version", "capital_adjustment_hash",
        "capital_adjustment_control", "target_realized_wallet",
        "capital-adjustment:", "capital_transfer", "house/reserve",
        "expected_version", "next_version", "evidence_watermark",
    ):
        assert marker in compact
    assert "allocation_pct is null" in compact
    assert "opening_allocation" in compact
    assert "approved_capital_transfers" in compact
    assert "sqlstate" not in compact or "23514" in compact
    assert "jsonb_array_length" in compact and "256" in compact
    assert "collate \"c\"" in compact


def test_fixed_reset_wrapper_uses_exact_opening_targets_and_disables_legacy_capability():
    compact = _compact()
    assert "function public.create_fixed_accounting_reset_preview" in compact
    assert "function public.activate_fixed_accounting_reset" in compact
    assert "fixed reset target total exceeds signed baseline" in compact
    assert "allocation_basis" in compact and "'fixed_amount'" in compact
    assert "revoke execute on function public.activate_accounting_reset" in compact
    assert "grant execute on function public.activate_fixed_accounting_reset" in compact


def test_reservation_and_lease_lifecycle_is_fenced_and_decimal_only():
    compact = _compact()
    for state in (
        "held", "submitting", "submitted", "partially_filled", "filled",
        "release_pending", "released", "expired_blocked",
        "mutating", "recovery_required",
    ):
        assert state in compact
    for marker in (
        "held_quantity", "committed_quantity", "risk_valuation_at",
        "binance_reflected_at", "fencing_generation",
        "evaluate_strategy_capital_reservation",
        "reserve_strategy_capital", "read_strategy_capital_snapshot",
    ):
        assert marker in compact
    assert "numeric(38, 18)" in compact
    assert "double precision" not in compact


def test_authoritative_lifecycle_functions_are_named_and_narrow():
    compact = _compact()
    for function in (
        "mark_strategy_reservation_submitting",
        "mark_strategy_reservation_submitted",
        "consume_strategy_reservation",
        "release_strategy_reservation",
        "expire_strategy_reservations",
        "activate_strategy_instrument_claim",
        "begin_strategy_instrument_claim_release",
        "finalize_strategy_instrument_claim_release",
        "release_spot_buy_commitments_from_reduction",
        "recover_strategy_instrument_claim",
        "authorize_symbol_risk_configuration",
        "validate_symbol_risk_configuration_mutation",
        "complete_symbol_risk_configuration",
        "release_symbol_risk_configuration",
        "recover_symbol_risk_configuration",
        "release_proven_unsubmitted_strategy_reservation",
    ):
        assert f"function public.{function}" in compact
    assert "unknown submission outcome requires venue recovery" in compact
    assert "partial fill" in compact
    assert "function public.read_strategy_reservation_bootstrap" in compact


def test_foreground_symbol_risk_completion_is_exact_and_strategy_scoped():
    compact = _compact()
    signature = "create or replace function public.complete_symbol_risk_configuration"
    assert signature in compact
    function = compact.split(signature, 1)[1].split(
        "alter function public.complete_symbol_risk_configuration", 1
    )[0]
    for marker in (
        "p_lease_id uuid",
        "p_generation bigint",
        "p_owner_strategy_id text",
        "p_owner_instance_id text",
        "p_instrument_id text",
        "p_observed_leverage numeric",
        "p_observed_margin_mode text",
        "p_signed_readback_at timestamptz",
        "security definer",
        "lock_accounting_pool_epoch",
        "pg_advisory_xact_lock",
        "entry_intent",
        "requested_leverage",
        "margin_mode",
        "last_validated_step",
        "recovery_required",
        "released",
    ):
        assert marker in function
    assert function.index("lock_accounting_pool_epoch") < function.index(
        "pg_advisory_xact_lock"
    )
    assert (
        "grant execute on function public.complete_symbol_risk_configuration("
        " uuid,bigint,text,text,text,numeric,text,timestamptz) to strategy_user"
    ) in compact
    assert (
        "drop function public.complete_symbol_risk_configuration("
        " uuid,bigint,text,text,text,numeric,text,timestamptz)"
    ) in compact


def test_proven_unsubmitted_release_is_narrow_fixed_path_and_replay_safe():
    compact = _compact()
    function = compact.split(
        "create or replace function public.release_proven_unsubmitted_strategy_reservation",
        1,
    )[1].split(
        "alter function public.release_proven_unsubmitted_strategy_reservation", 1
    )[0]
    for marker in (
        "p_reservation_id uuid",
        "security definer",
        "set search_path = pg_catalog, public, pg_temp",
        "r.state<>'submitting'",
        "r.venue_order_id is not null",
        "r.committed_quantity<>0",
        "denied.event_type='denied'",
        "denied.reconciliation is false",
        "denied.venue_order_id is null",
        "denied.pool_id=r.pool_id",
        "denied.epoch_id=r.epoch_id",
        "denied.strategy_id=event_strategy_id",
        "denied.instrument_id=r.instrument_id",
        "denied.client_order_id=r.client_order_id",
        "local order denial lacks exact no-route proof",
        "intent.trader_id",
        "and client_order_id=r.client_order_id",
        "denied.pool_id is null",
        "_strategy_claim_release_projection",
        "'proof_order_event_id'",
        "'replayed'",
    ):
        assert marker in function
    assert "route_event.strategy_id in(r.strategy_id,event_strategy_id)" not in function
    assert "release_strategy_reservation(" not in function
    assert (
        "grant execute on function public."
        "release_proven_unsubmitted_strategy_reservation(uuid) to strategy_user"
    ) in compact
    assert (
        "revoke execute on function public.release_strategy_reservation"
        "(uuid,timestamptz,text)"
    ) in compact


def test_fill_consumption_uses_immutable_native_trader_identity():
    compact = _compact()
    function = compact.split(
        "create or replace function public.consume_strategy_reservation", 1
    )[1].split("alter function public.consume_strategy_reservation", 1)[0]
    for marker in (
        "select * into intent from public.order_events",
        "event_strategy_id:=coalesce(nullif(btrim(intent.trader_id),''),r.strategy_id)",
        "and strategy_id=event_strategy_id",
        "p_venue_order_id is null",
        "p_venue_order_id<>btrim(p_venue_order_id)",
        "p_venue_fill_id<>btrim(p_venue_fill_id)",
        "derived_requirement numeric(38,18)",
        "cumulative_filled_quantity numeric(38,18)",
        "target_committed numeric(38,18)",
        "normalized_fill_quantity numeric(38,18)",
        "normalized_fill_quantity is distinct from fill.last_qty",
        "cumulative_filled_quantity",
        "target_committed",
        "target_committed:=r.requested_quantity",
    ):
        assert marker in function
    assert function.index("p_venue_order_id is null") < function.index(
        "consumed_fill_evidence @>"
    )


def test_reservation_lifecycle_writer_locks_pool_before_durable_insert():
    compact = _compact()
    signature = (
        "create or replace function public."
        "record_strategy_reservation_lifecycle_event("
    )
    assert signature in compact
    function = compact.split(signature, 1)[1].split(
        "alter function public.record_strategy_reservation_lifecycle_event", 1
    )[0]
    assert "security definer" in function
    assert "set search_path = pg_catalog, public, pg_temp" in function
    assert function.index("lock_accounting_pool_epoch") < function.index(
        "insert into public.order_events"
    )
    for marker in (
        "r.state='released'",
        "immutable entry_intent lifecycle identity is missing",
        "lifecycle event identity is contradictory",
        "payload.strategy_id is distinct from event_strategy_id",
        "denied lifecycle evidence is not exact",
    ):
        assert marker in function
    assert (
        "grant execute on function public."
        "record_strategy_reservation_lifecycle_event(uuid,jsonb) to strategy_user"
    ) in compact


def test_direct_strategy_lifecycle_inserts_are_forced_through_protected_writer():
    compact = _compact()
    signature = (
        "create or replace function public."
        "reject_direct_strategy_reservation_lifecycle_event()"
    )
    assert signature in compact
    function = compact.split(signature, 1)[1].split(
        "alter function public.reject_direct_strategy_reservation_lifecycle_event", 1
    )[0]
    for marker in (
        "security definer",
        "new.instrument_id=r.instrument_id",
        "new.client_order_id=r.client_order_id",
        "protected reservation lifecycle writer is required",
    ):
        assert marker in function
    assert "r.state" not in function
    trigger = compact.split(
        "create trigger trg_reject_direct_strategy_reservation_lifecycle_event", 1
    )[1].split("execute function", 1)[0]
    assert "before insert on public.order_events" in trigger
    assert "when (current_user='strategy_user')" in trigger


def test_lifecycle_identity_guard_has_full_history_composite_index():
    source = _source()
    match = re.search(
        r'op\.create_index\(\s*'
        rf'"{LIFECYCLE_IDENTITY_INDEX}",\s*"capital_reservations",\s*'
        r'\[\s*"instrument_id",\s*"client_order_id"\s*\](?P<options>.*?)\)',
        source,
        re.DOTALL,
    )
    assert match is not None
    assert "postgresql_where" not in match.group("options")
    assert "unique=True" not in match.group("options")


def test_reservation_decision_is_identity_complete_shared_and_unit_explicit():
    compact = _compact()
    identity_signature = (
        "text,text,text,text,text,text,text"
    )
    assert (
        "function public.evaluate_strategy_capital_reservation("
        " p_pool_key text,p_strategy_id text,p_request_id text,p_instrument_id text,"
        " p_position_side text,p_order_class text,p_side text"
    ) in compact
    assert (
        f"alter function public.evaluate_strategy_capital_reservation({identity_signature})"
        in compact
    )
    assert "evaluate_strategy_capital_reservation(text,text,numeric)" not in compact
    assert "function public._strategy_reservation_decision" in compact
    for marker in (
        "strategy_entry_authority_evidence",
        "authority_epoch_id",
        "authority_allocation_version",
        "authority_allocation_config_hash",
        "authority_capital_adjustment_version",
        "authority_capital_adjustment_hash",
        "authority_frozen_allocated_budget",
        "sizing authority differs from current protected database state",
    ):
        assert marker in compact
    evaluate = compact.split(
        "create or replace function public.evaluate_strategy_capital_reservation", 1
    )[1].split("alter function public.evaluate_strategy_capital_reservation", 1)[0]
    reserve = compact.split(
        "create or replace function public.reserve_strategy_capital", 1
    )[1].split("alter function public.reserve_strategy_capital", 1)[0]
    decision = compact.split(
        "create or replace function public._strategy_reservation_decision", 1
    )[1].split("alter function public._strategy_reservation_decision", 1)[0]
    assert "_strategy_reservation_decision" in evaluate
    assert "_strategy_reservation_decision" in reserve
    for result_name in (
        "approved_order_quantity",
        "approved_reservation_requirement",
    ):
        assert result_name in decision
        assert result_name in reserve
    assert "intent.desired_quantity" in compact


def test_reservation_decision_native_side_comes_only_from_locked_authority():
    compact = _compact()
    decision = compact.split(
        "create or replace function public._strategy_reservation_decision", 1
    )[1].split("alter function public._strategy_reservation_decision", 1)[0]
    reserve = compact.split(
        "create or replace function public.reserve_strategy_capital", 1
    )[1].split("alter function public.reserve_strategy_capital", 1)[0]
    assert "'native_side',intent.side" in decision.replace(" ", "")
    assert "'native_side',reservation.side" in reserve.replace(" ", "")
    assert "'native_side',upper(p_side)" not in (decision + reserve).replace(" ", "")
    assert "intent.side not in ('buy','sell')" in decision


def test_symbol_mutation_validator_binds_full_identity_plan_and_intent_values():
    compact = _compact()
    validator = compact.split(
        "create or replace function public.validate_symbol_risk_configuration_mutation", 1
    )[1].split(
        "alter function public.validate_symbol_risk_configuration_mutation", 1
    )[0]
    for marker in (
        "p_lease_id uuid",
        "p_generation bigint",
        "p_owner_strategy_id text",
        "p_owner_instance_id text",
        "p_instrument_id text",
        "p_mutation_plan jsonb",
        "p_step_index bigint",
        "mutation_plan",
        "last_validated_step",
        "entry_intent",
        "requested_leverage",
        "margin_mode",
        "recovery_required",
    ):
        assert marker in validator
    assert "security definer" in validator
    assert "set search_path = pg_catalog, public, pg_temp" in validator
    assert "commit_symbol_risk_configuration(uuid,bigint,text)" not in compact
    sdk_source = (ROOT / "nui/sdk/client.py").read_text(encoding="utf-8")
    assert "commit_symbol_risk_configuration" not in sdk_source
    assert (
        "grant execute on function public.validate_symbol_risk_configuration_mutation("
        " uuid,bigint,text,text,text,jsonb,bigint) to strategy_user"
    ) in compact


def test_reservation_decision_locks_and_denies_canonical_claim_conflicts():
    compact = _compact()
    decision = compact.split(
        "create or replace function public._strategy_reservation_decision", 1
    )[1].split("alter function public._strategy_reservation_decision", 1)[0]
    reserve = compact.split(
        "create or replace function public.reserve_strategy_capital", 1
    )[1].split("alter function public.reserve_strategy_capital", 1)[0]
    assert "pg_advisory_xact_lock" in decision
    assert (
        "lower(pool.pool_key)||e'\\x1f'||upper(intent.instrument_id)" in decision
    )
    assert "strategy_instrument_claims" in decision
    assert "order by existing.claim_id for update" in decision
    assert "existing.position_side='both'" in decision
    assert "upper(p_position_side)='both'" in decision
    assert "existing.position_side=upper(p_position_side)" in decision
    assert "strategy instrument claim conflicts with immutable entry intent" in decision
    assert "insert into public.strategy_instrument_claims" in reserve
    assert "or not exists(" not in reserve


def test_entry_claim_reuse_and_lease_acquire_share_canonical_authority():
    compact = _compact()
    decision = compact.split(
        "create or replace function public._strategy_reservation_decision", 1
    )[1].split("alter function public._strategy_reservation_decision", 1)[0]
    acquire = compact.split(
        "create or replace function public.acquire_symbol_risk_configuration_lease", 1
    )[1].split(
        "alter function public.acquire_symbol_risk_configuration_lease", 1
    )[0]
    activate = compact.split(
        "create or replace function public.activate_strategy_instrument_claim", 1
    )[1].split("alter function public.activate_strategy_instrument_claim", 1)[0]
    assert "upper(p_order_class)='entry_increase'" in decision
    assert "existing.lifecycle_state='active'" in decision
    assert "existing.epoch_id=epoch.id" in decision
    assert "existing.strategy_id=trim(p_strategy_id)" in decision
    assert "lower(r.pool_key)||e'\\x1f'||upper(r.instrument_id)" in acquire
    assert "lower(p_pool_key)||e'\\x1f'||upper(p_instrument_id)" not in acquire
    assert "where claim_id=r.claim_id for update" in acquire
    assert "where claim_id=r.claim_id for update" in activate
    assert "shared_owner_claim:=c.reservation_id is distinct from r.reservation_id" in activate


def test_reservation_claim_association_is_durable_immutable_and_domain_bound():
    compact = _compact()
    assert 'sa.column("claim_id", postgresql.uuid(as_uuid=true), nullable=false)' in compact
    assert "fk_capital_reservations_claim" in compact
    assert "deferrable=true" in compact
    assert 'initially="deferred"' in compact
    assert "protect_capital_reservation_claim_association" in compact
    assert "capital reservation claim association is immutable" in compact
    assert "capital reservation claim association domain is invalid" in compact
    for function_name in (
        "activate_strategy_instrument_claim",
        "acquire_symbol_risk_configuration_lease",
        "recover_strategy_instrument_claim",
        "recover_symbol_risk_configuration",
        "recover_orphaned_capital_reservation",
        "read_strategy_reservation_bootstrap",
    ):
        function = compact.split(
            f"function public.{function_name}", 1
        )[1].split(f"alter function public.{function_name}", 1)[0]
        assert "claim_id" in function
    bootstrap = compact.split(
        "create or replace function public.read_strategy_reservation_bootstrap", 1
    )[1].split("alter function public.read_strategy_reservation_bootstrap", 1)[0]
    assert "claim_id uuid,reservation_id uuid,pool_id uuid,pool_key text" in bootstrap
    assert "select c.claim_id,r.reservation_id,p.id,r.pool_key" in bootstrap
    assert "c.claim_id=r.claim_id" in bootstrap
    assert "join lateral" not in bootstrap


def test_decision_denies_every_other_request_symbol_lease_on_canonical_intent():
    compact = _compact()
    decision = compact.split(
        "create or replace function public._strategy_reservation_decision", 1
    )[1].split("alter function public._strategy_reservation_decision", 1)[0]
    assert "l.pool_id=pool.id" in decision
    assert "upper(l.instrument_id)=upper(intent.instrument_id)" in decision
    assert "l.owner_strategy_id<>trim(p_strategy_id)" not in decision
    assert "lease_owner.request_id=trim(p_request_id)" in decision
    assert "symbol risk configuration lease is held by another request" in decision


def test_symbol_mutation_and_claim_release_are_closed_over_full_scope():
    compact = _compact()
    acquire = compact.split(
        "create or replace function public.acquire_symbol_risk_configuration_lease", 1
    )[1].split(
        "alter function public.acquire_symbol_risk_configuration_lease", 1
    )[0]
    for marker in (
        "order by symbol_claim.claim_id for update",
        "order by symbol_reservation.reservation_id for update",
        "order by symbol_order.id for update",
        "symbol-wide risk mutation is unsafe",
        "symbol_reservation.claim_id<>r.claim_id",
        "symbol_claim.claim_id<>r.claim_id",
        "open_orders",
        "positions",
    ):
        assert marker in acquire
    assert "function public._strategy_claim_release_projection" in compact
    projection = compact.split(
        "create or replace function public._strategy_claim_release_projection", 1
    )[1].split("alter function public._strategy_claim_release_projection", 1)[0]
    assert "linked.claim_id=p_claim_id" in projection
    assert "linked.reservation_id<>p_target_reservation_id" in projection
    assert "linked.state<>'released'" in projection
    assert "pending increasing order" in projection
    for function_name in (
        "begin_strategy_instrument_claim_release",
        "finalize_strategy_instrument_claim_release",
    ):
        function = compact.split(
            f"create or replace function public.{function_name}", 1
        )[1].split(f"alter function public.{function_name}", 1)[0]
        assert "_strategy_claim_release_projection" in function
    recovery = compact.split(
        "create or replace function public.recover_orphaned_capital_reservation", 1
    )[1].split("alter function public.recover_orphaned_capital_reservation", 1)[0]
    assert "order by linked.reservation_id for update" in recovery
    assert "surviving linked ownership" in recovery


def test_symbol_lease_acquire_requires_current_exact_signed_exposure_on_replay():
    compact = _compact()
    acquire = compact.split(
        "create or replace function public.acquire_symbol_risk_configuration_lease", 1
    )[1].split(
        "alter function public.acquire_symbol_risk_configuration_lease", 1
    )[0]
    for marker in (
        "fresh.status is distinct from 'healthy'",
        "not coalesce(fresh.entry_authorization_enabled,false)",
        "snapshot.freshness_state is distinct from 'fresh'",
        "fresh.source_fresh_at is distinct from snapshot.fetched_at",
        "fresh.evidence_watermark is distinct from snapshot.raw_payload_hash",
        "snapshot.fetched_at<clock_timestamp()-interval '30 seconds'",
        "snapshot.source_event_time<clock_timestamp()-interval '30 seconds'",
        "snapshot.fetched_at>clock_timestamp()+interval '1 second'",
        "snapshot.source_event_time>clock_timestamp()+interval '1 second'",
        "jsonb_typeof(snapshot.raw_payload->'open_orders') is distinct from 'array'",
        "jsonb_typeof(snapshot.raw_payload->'positions') is distinct from 'array'",
        "signed symbol exposure evidence is unsafe",
    ):
        assert marker in acquire
    evidence_check = acquire.index("fresh.status is distinct from 'healthy'")
    replay_check = acquire.index("if r.lease_id is not null")
    assert evidence_check < replay_check


def test_symbol_lease_owner_instance_is_canonical_and_byte_exact():
    compact = _compact()
    acquire = compact.split(
        "create or replace function public.acquire_symbol_risk_configuration_lease", 1
    )[1].split(
        "alter function public.acquire_symbol_risk_configuration_lease", 1
    )[0]
    validator = compact.split(
        "create or replace function public.validate_symbol_risk_configuration_mutation", 1
    )[1].split(
        "alter function public.validate_symbol_risk_configuration_mutation", 1
    )[0]
    assert "existing.owner_instance_id=p_instance_id" in acquire
    assert "existing.owner_instance_id=trim(p_instance_id)" not in acquire
    assert "trim(p_instance_id),'held'" not in acquire
    assert "p_owner_instance_id is null" in validator
    assert "p_owner_instance_id is distinct from btrim(p_owner_instance_id)" in validator
    assert "l.owner_instance_id is distinct from p_owner_instance_id" in validator
    assert "l.owner_instance_id is distinct from trim(p_owner_instance_id)" not in validator


def test_symbol_lease_generation_checks_are_null_safe_in_every_transition():
    compact = _compact()
    transition = compact.split(
        "create or replace function public.transition_symbol_risk_configuration_lease", 1
    )[1].split(
        "alter function public.transition_symbol_risk_configuration_lease", 1
    )[0]
    release = compact.split(
        "create or replace function public.release_symbol_risk_configuration", 1
    )[1].split(
        "alter function public.release_symbol_risk_configuration", 1
    )[0]
    recovery = compact.split(
        "create or replace function public.recover_symbol_risk_configuration", 1
    )[1].split(
        "alter function public.recover_symbol_risk_configuration", 1
    )[0]
    for body in (transition, release, recovery):
        assert "fencing_generation is distinct from p_generation" in body
        assert "fencing_generation<>p_generation" not in body


def test_pre_route_expiry_is_fenced_without_blocking_post_route_recovery():
    compact = _compact()
    acquire = compact.split(
        "create or replace function public.acquire_symbol_risk_configuration_lease", 1
    )[1].split(
        "alter function public.acquire_symbol_risk_configuration_lease", 1
    )[0]
    activate = compact.split(
        "create or replace function public.activate_strategy_instrument_claim", 1
    )[1].split(
        "alter function public.activate_strategy_instrument_claim", 1
    )[0]
    validate = compact.split(
        "create or replace function public.validate_symbol_risk_configuration_mutation", 1
    )[1].split(
        "alter function public.validate_symbol_risk_configuration_mutation", 1
    )[0]
    for body in (acquire, validate):
        assert "r.expires_at<=clock_timestamp()" in body
        assert "r.held_quantity is distinct from r.approved_quantity" in body
        assert "r.committed_quantity<>0" in body
    assert "p_expires_at>r.expires_at" in acquire
    assert "where claim_id=r.claim_id for update" in validate
    assert "shared_owner_claim" in validate
    assert activate.index("r.expires_at<=clock_timestamp()") < activate.index(
        "if r.state='submitting'"
    )
    for function in (
        "mark_strategy_reservation_submitted",
        "consume_strategy_reservation",
        "finalize_strategy_reservation_terminal",
        "release_strategy_reservation",
        "recover_orphaned_capital_reservation",
    ):
        body = compact.split(f"create or replace function public.{function}", 1)[1].split(
            f"alter function public.{function}", 1
        )[0]
        assert "r.expires_at<=clock_timestamp()" not in body


def test_release_proofs_canonicalize_cross_and_crossed_without_mutation_aliasing():
    compact = _compact()
    proof = compact.split(
        "create or replace function public._symbol_risk_configuration_release_proof", 1
    )[1].split(
        "alter function public._symbol_risk_configuration_release_proof", 1
    )[0]
    release = compact.split(
        "create or replace function public.release_symbol_risk_configuration", 1
    )[1].split(
        "alter function public.release_symbol_risk_configuration", 1
    )[0]
    for body in (proof, release):
        assert "in('cross','crossed')then'cross'" in body.replace(" ", "")
    mutation = compact.split(
        "create or replace function public.validate_symbol_risk_configuration_mutation", 1
    )[1].split(
        "alter function public.validate_symbol_risk_configuration_mutation", 1
    )[0]
    assert "step_value is distinct from intent.margin_mode" in mutation


def test_security_and_downgrade_contract_is_fail_closed():
    compact = _compact()
    assert "security definer" in compact
    assert "set search_path = pg_catalog, public, pg_temp" in compact
    assert "owner to accounting_owner" in compact
    assert "revoke all on table public.capital_reservations from public" in compact
    assert "revoke all on table public.symbol_risk_configuration_leases from public" in compact
    assert "to strategy_user" in compact
    assert "to accounting_manager" in compact
    assert "refusing downgrade 016" in compact
    assert "capital_reservations" in compact.split("def downgrade", 1)[1]
    assert "symbol_risk_configuration_leases" in compact.split("def downgrade", 1)[1]


def test_review_hardening_contract_is_persisted_and_fail_closed():
    compact = _compact()
    for marker in (
        "consumed_fill_evidence",
        "capital_risk_policy",
        "freshness_max_age_ms",
        "strategy_safety_buffer",
        "house_reserve_floor",
        "pool_safety_buffer",
        "interval '30 seconds'",
        "'correction'",
        "projection_fixed_basis",
        "allocation.allocation_basis<>''fixed_amount''",
    ):
        assert marker in compact
    assert "terminal venue order evidence is missing" in compact
    assert "r.binance_reflected_at is not null" not in compact.split(
        "create or replace function public.recover_orphaned_capital_reservation", 1
    )[1].split("alter function public.recover_orphaned_capital_reservation", 1)[0]


def test_second_review_authority_boundaries_are_explicit_and_fail_closed():
    compact = _compact()
    submitted = compact.split(
        "create or replace function public.mark_strategy_reservation_submitted", 1
    )[1].split("alter function public.mark_strategy_reservation_submitted", 1)[0]
    assert "p_binance_reflected_at" not in submitted
    assert "binance_reflected_at=" not in submitted
    assert "reflect_strategy_reservation_from_reconciliation" in compact
    assert "finalize_strategy_reservation_terminal" in compact
    assert (
        "grant execute on function public.reflect_strategy_reservation_from_reconciliation(uuid) "
        "to accounting_ingest,accounting_coordinator"
    ) in compact
    assert (
        "grant execute on function public.finalize_strategy_reservation_terminal(uuid) "
        "to accounting_coordinator"
    ) in compact
    assert "frozen_safety_buffer_pct" in compact
    assert "capital_policy_hash" in compact
    assert "config_capital_safety_buffer_pct" in compact
    assert "config_capital_policy_hash" in compact
    assert "clock_timestamp()+interval '1 second'" in compact
    snapshot = compact.split(
        "create function public.read_strategy_capital_snapshot", 1
    )[1].split("alter function public.read_strategy_capital_snapshot", 1)[0]
    assert "greatest(0,least(" in snapshot
    assert "fetched_at>clock_timestamp()+interval '1 second'" in snapshot
    assert "source_event_time>clock_timestamp()+interval '1 second'" in snapshot


def test_downgrade_restores_revision_015_functions_before_dropping_columns():
    downgrade = _compact().split("def downgrade", 1)[1]
    restore_validator = downgrade.index(
        "create or replace function public.validate_strategy_capital_allocation"
    )
    restore_reconciliation = downgrade.index(
        "create or replace function public.protect_account_reconciliation_run"
    )
    drop_basis = downgrade.index(
        'op.drop_column("strategy_capital_allocations", "allocation_basis"'
    )
    drop_control = downgrade.index(
        'op.drop_column("account_reconciliation_runs", "capital_adjustment_control"'
    )
    assert restore_validator < drop_basis
    assert restore_reconciliation < drop_control


def test_live_revision_016_catalog_and_direct_dml_are_fail_closed(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name='strategy_capital_allocations' "
            "AND column_name='allocation_basis'"
        )
        assert cursor.fetchone() == ("allocation_basis",)
        cursor.execute(
            "SELECT to_regclass('public.capital_reservations'),"
            "to_regclass('public.symbol_risk_configuration_leases')"
        )
        assert cursor.fetchone() == (
            "capital_reservations", "symbol_risk_configuration_leases",
        )
        cursor.execute("SET ROLE strategy_user")
        for table in ("capital_reservations", "symbol_risk_configuration_leases"):
            with pytest.raises(Exception, match="permission denied"):
                cursor.execute(f"INSERT INTO {table} DEFAULT VALUES")
        cursor.execute("RESET ROLE")


def test_live_lifecycle_identity_index_supports_trigger_predicate(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        _assert_lifecycle_identity_index(cursor)


def test_live_database_rejects_noncanonical_target_types_before_cast(
    accounting_journal_pg,  # noqa: F811
):
    _, connection = accounting_journal_pg
    invalid = [
        '[{"strategy_id":"S3","target_realized_wallet":1.0}]',
        '[{"strategy_id":"S3","target_realized_wallet":"1.00"}]',
        '[{"strategy_id":"S3","target_realized_wallet":"-1.000"}]',
        '[{"strategy_id":true,"target_realized_wallet":"1.000"}]',
    ]
    with connection.cursor() as cursor:
        for payload in invalid:
            with pytest.raises(Exception) as raised:
                cursor.execute(
                    "SELECT public.canonical_capital_target_vector(1,%s,%s::jsonb)",
                    ("0" * 64, payload),
                )
            assert getattr(raised.value, "pgcode", None) == "23514"


def test_live_empty_downgrade_restores_mutable_015_contract_and_reupgrades(
    accounting_journal_pg,  # noqa: F811
):
    name, connection = accounting_journal_pg
    downgraded = _manager_alembic(name, "downgrade 015_fix_nui_pnl_misattribution")
    assert downgraded.returncode == 0, downgraded.stdout + downgraded.stderr
    with connection.cursor() as cursor:
        cursor.execute("SELECT version_num FROM alembic_version")
        assert cursor.fetchone() == ("015_fix_nui_pnl_misattribution",)
        cursor.execute(
            "SELECT pg_get_functiondef('public.validate_strategy_capital_allocation()'::regprocedure),"
            "pg_get_functiondef('public.protect_account_reconciliation_run()'::regprocedure)"
        )
        validator, protector = cursor.fetchone()
        assert "allocation_basis" not in validator
        assert "CAPITAL_ADJUSTMENT_PREVIEW" not in protector
        pool_id, epoch_id = _pool_epoch(cursor, f"downgrade-016-{__import__('uuid').uuid4().hex[:8]}")
        cursor.execute("SELECT pool_key FROM accounting_pools WHERE id=%s", (pool_id,))
        pool_key = cursor.fetchone()[0]
        cursor.execute(
            "INSERT INTO strategy_capital_allocations("
            "pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
            "allocation_config_hash,activation_state,opening_allocation,"
            "approved_capital_transfers,actor,reason,audit_identity) VALUES("
            "%s,%s,%s,'S3',10,1,%s,'SHADOW',0,0,'operator','before','downgrade-mutation')",
            (pool_id, epoch_id, pool_key, "a" * 64),
        )
        cursor.execute(
            "UPDATE strategy_capital_allocations SET reason='after' "
            "WHERE pool_id=%s AND strategy_id='S3'", (pool_id,),
        )
    reupgraded = _manager_alembic(name, "upgrade 016_fixed_capital_reservations")
    assert reupgraded.returncode == 0, reupgraded.stdout + reupgraded.stderr
    with connection.cursor() as cursor:
        cursor.execute("SELECT version_num FROM alembic_version")
        assert cursor.fetchone() == ("016_fixed_capital_reservations",)
