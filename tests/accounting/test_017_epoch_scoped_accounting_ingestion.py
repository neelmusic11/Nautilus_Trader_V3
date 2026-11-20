"""Revision-017 reset-boundary ingestion contracts."""
from __future__ import annotations

from pathlib import Path
import re
import uuid

import pytest

from tests.accounting.test_012_accounting_journal import (
    _pool_epoch,
    accounting_journal_pg,  # noqa: F401
)


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "alembic/versions/017_epoch_scoped_accounting_ingestion.py"
REPOSITORY = ROOT / "ops/accounting-coordinator/repository.py"


def test_revision_017_scopes_venue_identity_to_accounting_epoch() -> None:
    assert MIGRATION.exists(), "forward revision 017 is required"
    source = re.sub(r"\s+", " ", MIGRATION.read_text(encoding="utf-8")).lower()
    assert 'revision = "017_epoch_scoped_ingestion"' in source
    assert 'down_revision = "016_fixed_capital_reservations"' in source
    assert "drop constraint uq_venue_account_event_identity" in source
    assert "unique nulls not distinct" in source
    assert "pool_id, epoch_id, source_endpoint, venue_identity" in source


def test_every_venue_event_conflict_uses_the_epoch_scoped_identity() -> None:
    source = re.sub(r"\s+", " ", REPOSITORY.read_text(encoding="utf-8")).lower()
    assert "on conflict (pool_id, source_endpoint, venue_identity)" not in source
    assert "on conflict (pool_id,source_endpoint,venue_identity)" not in source
    assert source.count(
        "on conflict (pool_id, epoch_id, source_endpoint, venue_identity)"
    ) >= 3
    assert source.count(
        "on conflict (pool_id,epoch_id,source_endpoint,venue_identity)"
    ) >= 1


def test_live_same_venue_identity_is_allowed_only_across_epochs(
    accounting_journal_pg,  # noqa: F811
) -> None:
    _, connection = accounting_journal_pg
    identity = f"binance_futures_income:demo:TRANSFER:{uuid.uuid4().hex}"
    with connection.cursor() as cursor:
        cursor.execute("SELECT version_num FROM alembic_version")
        assert cursor.fetchone() == ("019_accounting_source_settlement",)
        pool_id, old_epoch_id = _pool_epoch(cursor, "epoch-scoped-identity")
        cursor.execute(
            "UPDATE accounting_epochs SET state='CLOSED',closed_at=clock_timestamp() "
            "WHERE id=%s",
            (old_epoch_id,),
        )
        cursor.execute(
            "INSERT INTO accounting_epochs "
            "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,"
            "risk_timezone,actor,reason) VALUES "
            "(%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY',clock_timestamp(),"
            "'Asia/Dubai','schema-test','new demo reset') RETURNING id",
            (pool_id,),
        )
        new_epoch_id = cursor.fetchone()[0]

        def insert(epoch_id, payload_hash: str) -> None:
            cursor.execute(
                "INSERT INTO venue_account_events "
                "(pool_id,epoch_id,source_endpoint,event_type,asset,venue_identity,"
                "event_time,fetched_at,amount,raw_payload_hash,raw_payload) VALUES "
                "(%s,%s,'binance_fapi_v1_income','TRANSFER','USDT',%s,"
                "clock_timestamp(),clock_timestamp(),0.01,%s,'{}'::jsonb)",
                (pool_id, epoch_id, identity, payload_hash),
            )

        insert(old_epoch_id, "old-reset-payload")
        insert(new_epoch_id, "new-reset-payload")
        with pytest.raises(Exception) as raised:
            insert(new_epoch_id, "same-epoch-conflict")
        assert getattr(raised.value, "pgcode", None) == "23505"
        cursor.execute(
            "SELECT epoch_id,raw_payload_hash FROM venue_account_events "
            "WHERE pool_id=%s AND venue_identity=%s ORDER BY raw_payload_hash",
            (pool_id, identity),
        )
        assert set(cursor.fetchall()) == {
            (old_epoch_id, "old-reset-payload"),
            (new_epoch_id, "new-reset-payload"),
        }
