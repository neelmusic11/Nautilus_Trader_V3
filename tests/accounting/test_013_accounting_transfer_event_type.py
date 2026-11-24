"""Forward hotfix for Binance TRANSFER source-event canonicalization."""
from __future__ import annotations

from pathlib import Path

import pytest

from tests.accounting.test_012_accounting_journal import (
    _append,
    _manager_alembic,
    _pool_epoch,
    _posting,
    _venue_event,
    accounting_journal_pg,  # noqa: F401
)


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "alembic/versions/013_accounting_transfer_event_type.py"


def test_revision_013_is_forward_only_trigger_hotfix() -> None:
    source = MIGRATION.read_text(encoding="utf-8")
    assert 'revision = "013_accounting_transfer_type"' in source
    assert 'down_revision = "012_accounting_journal"' in source
    assert "source_row.event_type = 'TRANSFER'" in source
    assert "NEW.event_type = 'POOL_TRANSFER'" in source
    assert source.count("cash movement type does not match immutable venue event") == 2


def test_live_transfer_source_authorizes_only_pool_transfer(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, "futures-transfer-hotfix")
        source_id = _venue_event(
            cursor, pool_id, epoch_id, "income-transfer-1", "TRANSFER", "5000",
            asset="USDC",
        )
        journal_id = _append(
            cursor, epoch_id, source_id, "POOL_TRANSFER", "5000",
            [_posting(
                "HOUSE", "HOUSE/RESERVE", "POOL_TRANSFER", "5000",
                asset="USDC",
            )],
            key="venue:income-transfer-1", asset="USDC",
        )
        assert journal_id is not None

        for index, wrong_type in enumerate(("DEPOSIT", "WITHDRAWAL"), start=2):
            mismatched_source = _venue_event(
                cursor, pool_id, epoch_id, f"income-transfer-{index}",
                "TRANSFER", "5000", asset="USDC",
            )
            with pytest.raises(Exception, match="cash movement type does not match"):
                _append(
                    cursor, epoch_id, mismatched_source, wrong_type, "5000",
                    [_posting(
                        "HOUSE", "HOUSE/RESERVE", wrong_type, "5000",
                        asset="USDC",
                    )],
                    key=f"venue:income-transfer-{index}", asset="USDC",
                )


def test_live_downgrade_restores_literal_cash_type_guard(
    accounting_journal_pg,  # noqa: F811
) -> None:
    name, connection = accounting_journal_pg
    downgraded = _manager_alembic(name, "downgrade 012_accounting_journal")
    assert downgraded.returncode == 0, downgraded.stdout + downgraded.stderr
    with connection.cursor() as cursor:
        pool_id, epoch_id = _pool_epoch(cursor, "futures-transfer-downgrade")
        source_id = _venue_event(
            cursor, pool_id, epoch_id, "downgraded-transfer", "TRANSFER", "5000",
            asset="USDC",
        )
        with pytest.raises(Exception, match="cash movement type does not match"):
            _append(
                cursor, epoch_id, source_id, "POOL_TRANSFER", "5000",
                [_posting(
                    "HOUSE", "HOUSE/RESERVE", "POOL_TRANSFER", "5000",
                    asset="USDC",
                )],
                key="venue:downgraded-transfer", asset="USDC",
            )
