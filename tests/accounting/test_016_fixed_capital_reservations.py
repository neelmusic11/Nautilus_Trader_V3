"""Phase-4 integration contracts for revision 016.

These tests intentionally precede the production migration.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import uuid

from tests.accounting.test_012_accounting_journal import (
    _manager_alembic,
    accounting_journal_pg,  # noqa: F401 - registered for request.getfixturevalue
)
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


def test_revision_016_chains_from_current_nui_projection_revision() -> None:
    assert MIGRATION.is_file(), "revision 016 has not been ported"
    source = MIGRATION.read_text(encoding="utf-8")

    assert 'revision = "016_fixed_capital_reservations"' in source
    assert 'down_revision = "015_fix_nui_pnl_misattribution"' in source
    assert "015_fix_strategy_pnl_provenance" not in source


def test_empty_downgrade_restores_exact_015_unknown_semantics_then_reupgrades(
    request,
) -> None:
    assert MIGRATION.is_file(), "revision 016 has not been ported"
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
    assert (_git_blob_hash(REVISION_014), _git_blob_hash(INIT_55)) == immutable_hashes
