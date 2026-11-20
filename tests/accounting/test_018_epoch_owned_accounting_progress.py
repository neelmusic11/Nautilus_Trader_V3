"""Revision-018 epoch ownership for journal identity and ingestion progress."""
from __future__ import annotations

from pathlib import Path
import re
import uuid

import pytest

from tests.accounting.test_012_accounting_journal import (
    _append,
    _pool_epoch,
    _posting,
    accounting_journal_pg,  # noqa: F401
)


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "alembic/versions/018_epoch_owned_accounting_progress.py"
REPOSITORY = ROOT / "ops/accounting-coordinator/repository.py"
COORDINATOR = ROOT / "ops/accounting-coordinator/main.py"


def _compact(path: Path) -> str:
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8")).lower()


def test_revision_018_owns_journal_identity_and_watermarks_by_epoch() -> None:
    assert MIGRATION.exists(), "forward revision 018 is required"
    source = _compact(MIGRATION)
    assert 'revision = "018_epoch_owned_progress"' in source
    assert 'down_revision = "017_epoch_scoped_ingestion"' in source
    assert "pool_id,epoch_id,idempotency_key" in source
    assert "pool_id,epoch_id,source_endpoint" in source
    assert "fk_accounting_ingestion_watermark_epoch_pool" in source
    assert "refusing downgrade 018" in source


def test_repository_never_reads_or_overwrites_another_epoch_watermark() -> None:
    source = _compact(REPOSITORY)
    coordinator = _compact(COORDINATOR)
    assert "on conflict (pool_id, source_endpoint)" not in source
    assert "where pool_id=%s and source_endpoint=%s" not in source
    assert "insert into public.accounting_ingestion_watermarks" not in source
    assert "select * from public.advance_accounting_ingestion_watermark(" in source
    assert source.count("self._advance_ingestion_watermark(") == 3
    assert "def income_watermark(self, pool_id: str, epoch_id: str)" in source
    assert "def spot_watermarks(self, pool_id: str, epoch_id: str)" in source
    assert "income_watermark(pool_id, epoch_id)" in coordinator
    assert "spot_watermarks( pool_id, epoch_id )" in coordinator


def test_live_same_journal_key_and_watermark_are_isolated_by_epoch(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    journal_key = f"reset-journal:{uuid.uuid4().hex}"
    endpoint = f"binance_spot:trades:RESET{uuid.uuid4().hex[:8].upper()}"
    postings = [_posting("HOUSE", "HOUSE/UNATTRIBUTED", "UNATTRIBUTED", "1")]
    with connection.cursor() as cursor:
        cursor.execute("SELECT version_num FROM alembic_version")
        assert cursor.fetchone() == ("019_accounting_source_settlement",)
        pool_id, old_epoch_id = _pool_epoch(cursor, "epoch-owned-progress")
        old_journal_id = _append(
            cursor, old_epoch_id, None, "UNATTRIBUTED", "1", postings,
            key=journal_key,
        )
        cursor.execute(
            "INSERT INTO accounting_ingestion_watermarks "
            "(pool_id,epoch_id,source_endpoint,cursor_event_time,overlap_boundary,"
            "last_successful_fetch,coordinator_revision) VALUES "
            "(%s,%s,%s,'2026-10-28 00:00:00+00','2026-10-22 19:11:53+00',"
            "clock_timestamp(),'old-epoch')",
            (pool_id, old_epoch_id, endpoint),
        )
        cursor.execute(
            "UPDATE accounting_epochs SET state='CLOSED',closed_at=clock_timestamp() "
            "WHERE id=%s",
            (old_epoch_id,),
        )
        cursor.execute(
            "INSERT INTO accounting_epochs "
            "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,"
            "risk_timezone,actor,reason) VALUES "
            "(%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY',"
            "'2026-11-19 07:18:44+00','Asia/Dubai','schema-test','demo reset') "
            "RETURNING id",
            (pool_id,),
        )
        new_epoch_id = cursor.fetchone()[0]
        new_journal_id = _append(
            cursor, new_epoch_id, None, "UNATTRIBUTED", "1", postings,
            key=journal_key, event_time="2026-11-19 07:18:45+00",
        )
        assert new_journal_id != old_journal_id
        cursor.execute(
            "INSERT INTO accounting_ingestion_watermarks "
            "(pool_id,epoch_id,source_endpoint,cursor_event_time,overlap_boundary,"
            "last_successful_fetch,coordinator_revision) VALUES "
            "(%s,%s,%s,'2026-11-19 07:18:45+00','2026-11-19 07:18:44+00',"
            "clock_timestamp(),'new-epoch')",
            (pool_id, new_epoch_id, endpoint),
        )
        with pytest.raises(Exception) as raised:
            cursor.execute(
                "INSERT INTO accounting_ingestion_watermarks "
                "(pool_id,epoch_id,source_endpoint,coordinator_revision) "
                "VALUES (%s,%s,%s,'same-epoch-duplicate')",
                (pool_id, new_epoch_id, endpoint),
            )
        assert getattr(raised.value, "pgcode", None) == "23505"
        cursor.execute(
            "SELECT epoch_id,coordinator_revision FROM accounting_ingestion_watermarks "
            "WHERE pool_id=%s AND source_endpoint=%s ORDER BY coordinator_revision",
            (pool_id, endpoint),
        )
        assert set(cursor.fetchall()) == {
            (old_epoch_id, "old-epoch"),
            (new_epoch_id, "new-epoch"),
        }
