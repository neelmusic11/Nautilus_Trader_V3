"""Revision-019 source-settlement authority contracts."""
from __future__ import annotations

import hashlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "alembic/versions/019_accounting_source_settlement.py"

IMMUTABLE_MIGRATIONS = {
    "alembic/versions/014_extend_strategy_accounting.py": (
        "17ff8bd3145c6ac1465c5c02d72ad18d2f5b3e9f25c2ca74aaffc701a1c79312"
    ),
    "alembic/versions/015_fix_nui_pnl_misattribution.py": (
        "f0cbf7368ad78c803c0a116eeb28e142f42464aa92e309285d51f0a6485c3685"
    ),
    "alembic/versions/016_fixed_capital_reservations.py": (
        "2d6d98a5fe7017d90e91c278682d0a0f01ca15bd884e8a47a0e1c89456e8e330"
    ),
}


def _source() -> str:
    assert MIGRATION.exists(), "forward revision 019 is required"
    return MIGRATION.read_text(encoding="utf-8")


def test_revision_019_declares_split_reconciliation_and_watermark_authority() -> None:
    source = _source()
    for fragment in (
        'revision = "019_accounting_source_settlement"',
        'down_revision = "018_epoch_owned_progress"',
        "record_spot_account_reconciliation_run",
        "record_futures_account_reconciliation_with_settlement",
        "advance_accounting_ingestion_watermark",
        "_effective_futures_source_settlement_state_019",
        "materialize_futures_source_settlement_expiry",
    ):
        assert fragment in source


def test_revision_019_declares_fail_closed_grant_and_reader_lifecycle() -> None:
    source = _source()
    for fragment in (
        "SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
        "REVOKE INSERT,UPDATE,DELETE ON public.accounting_ingestion_watermarks",
        "_record_account_reconciliation_run_019_legacy_inner",
        "read_accounting_pool_reconciliation",
        "read_capital_reservation_health",
        "read_strategy_capital_snapshot",
        "RESTORE_PRE_019_DEFINITIONS_OWNERS_ACLS",
        "REFUSE_DOWNGRADE_WITH_SETTLEMENT_EVIDENCE",
    ):
        assert fragment in source


def test_revision_019_locks_exact_signatures_and_acl_lifecycle() -> None:
    source = _source()
    for fragment in (
        "record_spot_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) RETURNS uuid",
        "record_futures_account_reconciliation_with_settlement(uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean) RETURNS TABLE(reconciliation_run_id uuid,effective_status text,settlement_window_id uuid,first_seen_at timestamptz,deadline_at timestamptz,effective_expired boolean,block_reason text,entry_authorization_enabled boolean,expected_amount numeric,observed_amount numeric,difference numeric,expected_margin numeric,observed_margin numeric,margin_difference numeric,evidence_watermark text)",
        "advance_accounting_ingestion_watermark(uuid,uuid,text,timestamptz,timestamptz,text) RETURNS TABLE(cursor_event_time timestamptz,cursor_venue_identity text,overlap_boundary timestamptz,last_successful_fetch timestamptz,coordinator_revision text)",
        "materialize_futures_source_settlement_expiry(uuid,uuid) RETURNS TABLE(reconciliation_run_id uuid,effective_status text,settlement_window_id uuid,deadline_at timestamptz,block_reason text)",
        "_effective_futures_source_settlement_state_019(uuid,uuid) RETURNS TABLE(effective_status text,settlement_window_id uuid,first_seen_at timestamptz,deadline_at timestamptz,effective_expired boolean,block_reason text)",
        "_record_account_reconciliation_run_019_legacy_inner(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) RETURNS uuid",
        "REVOKE EXECUTE ON FUNCTION public._record_account_reconciliation_run_019_legacy_inner(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
        "GRANT EXECUTE ON FUNCTION public.record_spot_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) TO accounting_ingest",
        "GRANT EXECUTE ON FUNCTION public.record_futures_account_reconciliation_with_settlement(uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean) TO accounting_ingest",
        "GRANT EXECUTE ON FUNCTION public.advance_accounting_ingestion_watermark(uuid,uuid,text,timestamptz,timestamptz,text) TO accounting_ingest",
        "GRANT EXECUTE ON FUNCTION public.materialize_futures_source_settlement_expiry(uuid,uuid) TO accounting_ingest",
        "ALTER FUNCTION public._effective_futures_source_settlement_state_019(uuid,uuid) OWNER TO accounting_owner",
        "REVOKE ALL ON FUNCTION public._effective_futures_source_settlement_state_019(uuid,uuid) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
        "REVOKE INSERT,UPDATE,DELETE ON public.accounting_ingestion_watermarks FROM accounting_ingest",
        "GRANT SELECT ON public.accounting_ingestion_watermarks TO accounting_ingest",
        "read_accounting_pool_reconciliation(uuid) RETURNS jsonb OWNER accounting_owner EXECUTE accounting_reset_intent",
        "read_capital_reservation_health(uuid) RETURNS jsonb OWNER accounting_owner EXECUTE accounting_manager,relay_rw",
        "read_strategy_capital_snapshot(text,text) RETURNS TABLE(pool_key text,epoch_id uuid,epoch_state text,pool_eligibility text,allocation_version bigint,allocation_config_hash text,activation_state text,allocation_pct numeric,opening_allocation numeric,approved_capital_transfers numeric,frozen_allocated_budget numeric,allocation_basis text,capital_adjustment_version bigint,capital_adjustment_hash text,realized_wallet numeric,held_quantity numeric,committed_quantity numeric,physical_headroom numeric,max_deployable numeric,source_fresh_at timestamptz,block_reason text) OWNER accounting_owner EXECUTE strategy_user",
        "DOWNGRADE RESTORE record_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) OWNER accounting_owner EXECUTE accounting_ingest",
        "DOWNGRADE RESTORE GRANT SELECT,INSERT,UPDATE ON public.accounting_ingestion_watermarks TO accounting_ingest",
        "DOWNGRADE RESTORE EXACT READER DEFINITIONS OWNERS ACLS BEFORE DROPPING EFFECTIVE HELPER",
    ):
        assert fragment in source


def test_revision_019_binds_each_definer_to_owner_search_path_and_private_acl() -> None:
    source = _source()
    signatures = (
        "record_spot_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean)",
        "record_futures_account_reconciliation_with_settlement(uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean)",
        "advance_accounting_ingestion_watermark(uuid,uuid,text,timestamptz,timestamptz,text)",
        "materialize_futures_source_settlement_expiry(uuid,uuid)",
    )
    for signature in signatures:
        assert (
            f"{signature} OWNER accounting_owner SECURITY DEFINER "
            "SET search_path=pg_catalog,public,pg_temp"
        ) in source
        assert (
            f"REVOKE ALL ON FUNCTION public.{signature} FROM "
            "PUBLIC,accounting_ingest,accounting_coordinator,"
            "accounting_manager,strategy_user"
        ) in source
        grant = (
            f"GRANT EXECUTE ON FUNCTION public.{signature} TO accounting_ingest"
        )
        revoke = f"REVOKE ALL ON FUNCTION public.{signature} FROM "
        assert source.index(revoke) < source.index(grant)
    assert (
        "_effective_futures_source_settlement_state_019(uuid,uuid) "
        "OWNER accounting_owner SECURITY DEFINER "
        "SET search_path=pg_catalog,public,pg_temp"
    ) in source


def test_revision_014_015_016_remain_byte_immutable() -> None:
    for relative, expected_sha256 in IMMUTABLE_MIGRATIONS.items():
        actual = hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
        assert actual == expected_sha256, relative
