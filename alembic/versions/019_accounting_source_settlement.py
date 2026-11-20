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
)


def upgrade() -> None:
    """Refuse execution until revision-019 behavioral tests are implemented."""
    raise RuntimeError("revision 019 is a contract scaffold, not executable")


def downgrade() -> None:
    """Refuse execution until exact pre-019 restoration is implemented."""
    raise RuntimeError("revision 019 downgrade is not implemented")
