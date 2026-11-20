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


def test_revision_014_015_016_remain_byte_immutable() -> None:
    for relative, expected_sha256 in IMMUTABLE_MIGRATIONS.items():
        actual = hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()
        assert actual == expected_sha256, relative
