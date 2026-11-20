"""019 — bound Futures source settlement and ingestion-watermark authority."""
from __future__ import annotations


revision = "019_accounting_source_settlement"
down_revision = "018_epoch_owned_progress"
branch_labels = None
depends_on = None


# Static public/private lifecycle markers locked before behavioral TDD.  These
# are intentionally data, not executable SQL; upgrade/downgrade stay fail-closed
# until the corresponding disposable-PostgreSQL REDs exist.
CONTRACT_MARKERS = (
    "record_spot_account_reconciliation_run",
    "record_futures_account_reconciliation_with_settlement",
    "advance_accounting_ingestion_watermark",
    "_effective_futures_source_settlement_state_019",
    "materialize_futures_source_settlement_expiry",
    "SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
    "REVOKE INSERT,UPDATE,DELETE ON public.accounting_ingestion_watermarks",
    "_record_account_reconciliation_run_019_legacy_inner",
    "read_accounting_pool_reconciliation",
    "read_capital_reservation_health",
    "read_strategy_capital_snapshot",
    "RESTORE_PRE_019_DEFINITIONS_OWNERS_ACLS",
    "REFUSE_DOWNGRADE_WITH_SETTLEMENT_EVIDENCE",
    "record_spot_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) RETURNS uuid",
    "record_futures_account_reconciliation_with_settlement(uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean) RETURNS TABLE(reconciliation_run_id uuid,effective_status text,settlement_window_id uuid,first_seen_at timestamptz,deadline_at timestamptz,effective_expired boolean,block_reason text,entry_authorization_enabled boolean,expected_amount numeric,observed_amount numeric,difference numeric,expected_margin numeric,observed_margin numeric,margin_difference numeric,evidence_watermark text)",
    "advance_accounting_ingestion_watermark(uuid,uuid,text,timestamptz,timestamptz,text) RETURNS TABLE(cursor_event_time timestamptz,cursor_venue_identity text,overlap_boundary timestamptz,last_successful_fetch timestamptz,coordinator_revision text)",
    "materialize_futures_source_settlement_expiry(uuid,uuid) RETURNS TABLE(reconciliation_run_id uuid,effective_status text,settlement_window_id uuid,deadline_at timestamptz,block_reason text)",
    "_effective_futures_source_settlement_state_019(uuid,uuid) RETURNS TABLE(effective_status text,settlement_window_id uuid,first_seen_at timestamptz,deadline_at timestamptz,effective_expired boolean,block_reason text)",
    "_record_account_reconciliation_run_019_legacy_inner(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) RETURNS uuid",
    "REVOKE EXECUTE ON FUNCTION public._record_account_reconciliation_run_019_legacy_inner(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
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
    "record_spot_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) OWNER accounting_owner SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
    "REVOKE ALL ON FUNCTION public.record_spot_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
    "GRANT EXECUTE ON FUNCTION public.record_spot_account_reconciliation_run(uuid,text,text,bigint,numeric,numeric,timestamptz,text,text,boolean) TO accounting_ingest",
    "record_futures_account_reconciliation_with_settlement(uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean) OWNER accounting_owner SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
    "REVOKE ALL ON FUNCTION public.record_futures_account_reconciliation_with_settlement(uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
    "GRANT EXECUTE ON FUNCTION public.record_futures_account_reconciliation_with_settlement(uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean) TO accounting_ingest",
    "advance_accounting_ingestion_watermark(uuid,uuid,text,timestamptz,timestamptz,text) OWNER accounting_owner SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
    "REVOKE ALL ON FUNCTION public.advance_accounting_ingestion_watermark(uuid,uuid,text,timestamptz,timestamptz,text) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
    "GRANT EXECUTE ON FUNCTION public.advance_accounting_ingestion_watermark(uuid,uuid,text,timestamptz,timestamptz,text) TO accounting_ingest",
    "materialize_futures_source_settlement_expiry(uuid,uuid) OWNER accounting_owner SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
    "REVOKE ALL ON FUNCTION public.materialize_futures_source_settlement_expiry(uuid,uuid) FROM PUBLIC,accounting_ingest,accounting_coordinator,accounting_manager,strategy_user",
    "GRANT EXECUTE ON FUNCTION public.materialize_futures_source_settlement_expiry(uuid,uuid) TO accounting_ingest",
    "_effective_futures_source_settlement_state_019(uuid,uuid) OWNER accounting_owner SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp",
)


def upgrade() -> None:
    """Refuse execution until revision-019 behavioral tests are implemented."""
    raise RuntimeError("revision 019 is a contract scaffold, not executable")


def downgrade() -> None:
    """Refuse execution until exact pre-019 restoration is implemented."""
    raise RuntimeError("revision 019 downgrade is not implemented")
