"""Revision-019 source-settlement authority contracts."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from threading import Event

import pytest

from tests.accounting.test_011_accounting_observation import (  # noqa: F401
    _manager_alembic,
    accounting_pg,
)
from tests.accounting.test_capital_transfers_atomic import _fixed_allocation


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "alembic/versions/019_accounting_source_settlement.py"
COORDINATOR = ROOT / "ops/accounting-coordinator"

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


def _load_coordinator_module(name: str):
    spec = importlib.util.spec_from_file_location(name, COORDINATOR / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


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


def _insert_watermark_domain(cur, *, key: str, kind: str, cutoff: datetime):
    account_mode = "SINGLE_ASSET" if kind == "FUTURES" else "SPOT"
    cur.execute(
        """
        INSERT INTO public.accounting_pools
            (pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,
             eligibility_state)
        VALUES (%s,'BINANCE',%s,%s,'USDT',%s,'RECONSTRUCTING')
        RETURNING id
        """,
        (key, f"account-{key}", kind, account_mode),
    )
    pool_id = cur.fetchone()[0]
    cur.execute("SELECT public.initialize_accounting_risk_timezone('UTC')")
    cur.execute(
        """
        INSERT INTO public.accounting_epochs
            (pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,
             risk_timezone,actor,reason,tie_out_evidence)
        VALUES (%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY',%s,
                'UTC','task47-test','watermark writer RED',%s::jsonb)
        RETURNING id
        """,
        (
            pool_id,
            cutoff,
            '{"spot_symbol_registry":[["BTCUSDT","BTC","USDT"]]}'
            if kind == "SPOT"
            else "{}",
        ),
    )
    return pool_id, cur.fetchone()[0]


def _watermark_state(cur):
    cur.execute(
        """
        SELECT pg_catalog.to_jsonb(watermark)::text
          FROM public.accounting_ingestion_watermarks watermark
         ORDER BY pool_id,epoch_id,source_endpoint
        """
    )
    return tuple(row[0] for row in cur.fetchall())


def _advance(cur, pool_id, epoch_id, endpoint, cursor, overlap, revision="task47"):
    cur.execute(
        """
        SELECT * FROM public.advance_accounting_ingestion_watermark(
            %s,%s,%s,%s,%s,%s
        )
        """,
        (pool_id, epoch_id, endpoint, cursor, overlap, revision),
    )
    return cur.fetchone()


def test_live_watermark_writer_validates_domain_time_identity_and_acl(
    accounting_pg,  # noqa: F811
) -> None:
    """The protected writer is the only runtime path to durable progress."""
    _, conn = accounting_pg
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=1)
    with conn.cursor() as cur:
        futures_pool, futures_epoch = _insert_watermark_domain(
            cur, key="task47-futures", kind="FUTURES", cutoff=cutoff
        )
        spot_pool, spot_epoch = _insert_watermark_domain(
            cur, key="task47-spot", kind="SPOT", cutoff=cutoff
        )
        closed_pool, closed_epoch = _insert_watermark_domain(
            cur, key="task47-closed", kind="FUTURES", cutoff=cutoff
        )
        cur.execute(
            """
            UPDATE public.accounting_epochs
               SET state='CLOSED',closed_at=clock_timestamp()
             WHERE id=%s
            """,
            (closed_epoch,),
        )
        cur.execute(
            """
            INSERT INTO public.venue_account_events
                (pool_id,epoch_id,source_endpoint,event_type,asset,symbol,
                 venue_transaction_id,venue_identity,event_time,fetched_at,
                 amount,raw_payload_hash,raw_payload)
            VALUES
                (%s,%s,'binance_fapi_v1_income','FUNDING_FEE','USDT',NULL,
                 '1','income-older',%s,%s,0,'hash-older','{}'::jsonb),
                (%s,%s,'binance_fapi_v1_income','COMMISSION','USDT','BTCUSDT',
                 '2','income-covered',%s,%s,0,'hash-covered','{}'::jsonb),
                (%s,%s,'binance_fapi_v1_income','COMMISSION','USDT','BTCUSDT',
                 '3','income-after-cursor',%s,%s,0,'hash-after','{}'::jsonb)
            """,
            (
                futures_pool,
                futures_epoch,
                now - timedelta(minutes=30),
                now - timedelta(minutes=29),
                futures_pool,
                futures_epoch,
                now - timedelta(minutes=20),
                now - timedelta(minutes=19),
                futures_pool,
                futures_epoch,
                now - timedelta(minutes=5),
                now - timedelta(minutes=4),
            ),
        )

        cursor = now - timedelta(minutes=10)
        overlap = now - timedelta(minutes=40)
        cur.execute("SET ROLE accounting_ingest")
        futures = _advance(
            cur, futures_pool, futures_epoch, "binance_fapi_v1_income",
            cursor, overlap,
        )
        assert futures[:3] == (cursor, "income-covered", overlap)
        assert futures[3] >= now
        assert futures[4] == "task47"
        no_new_event = _advance(
            cur,
            futures_pool,
            futures_epoch,
            "binance_fapi_v1_income",
            now - timedelta(minutes=8),
            overlap,
        )
        assert no_new_event[1] == "income-covered"

        for endpoint in (
            "binance_spot:trades:BTCUSDT",
            "binance_spot:deposits",
            "binance_spot:withdrawals",
            "binance_spot:transfers:MAIN_UMFUTURE",
            "binance_spot:transfers:UMFUTURE_MAIN",
        ):
            spot = _advance(
                cur, spot_pool, spot_epoch, endpoint, cursor, overlap
            )
            assert spot[:3] == (cursor, None, overlap)

        # A pre-019 owner/manual row may carry a Spot identity.  The protected
        # update path must actively clear it instead of preserving it.
        cur.execute("RESET ROLE")
        cur.execute(
            """
            UPDATE public.accounting_ingestion_watermarks
               SET cursor_venue_identity='legacy-spot-identity'
             WHERE pool_id=%s AND epoch_id=%s
               AND source_endpoint='binance_spot:trades:BTCUSDT'
            """,
            (spot_pool, spot_epoch),
        )
        cur.execute("SET ROLE accounting_ingest")
        spot_update = _advance(
            cur,
            spot_pool,
            spot_epoch,
            "binance_spot:trades:BTCUSDT",
            cursor,
            overlap,
        )
        assert spot_update[1] is None

        invalid_calls = (
            (futures_pool, spot_epoch, "binance_fapi_v1_income", cursor, overlap, "task47"),
            (closed_pool, closed_epoch, "binance_fapi_v1_income", cursor, overlap, "task47"),
            (futures_pool, futures_epoch, "binance_spot:deposits", cursor, overlap, "task47"),
            (spot_pool, spot_epoch, "binance_fapi_v1_income", cursor, overlap, "task47"),
            (spot_pool, spot_epoch, "binance_spot:trades:ETHUSDT", cursor, overlap, "task47"),
            (spot_pool, spot_epoch, "binance_spot:unknown", cursor, overlap, "task47"),
            (spot_pool, spot_epoch, "binance_spot:deposits", None, overlap, "task47"),
            (spot_pool, spot_epoch, "binance_spot:deposits", cursor, None, "task47"),
            (spot_pool, spot_epoch, "binance_spot:deposits", "infinity", overlap, "task47"),
            (spot_pool, spot_epoch, "binance_spot:deposits", cursor, "-infinity", "task47"),
            (spot_pool, spot_epoch, "binance_spot:deposits", cutoff - timedelta(seconds=1), cutoff - timedelta(seconds=1), "task47"),
            (spot_pool, spot_epoch, "binance_spot:deposits", cursor, cursor + timedelta(seconds=1), "task47"),
            (spot_pool, spot_epoch, "binance_spot:deposits", now + timedelta(minutes=1), overlap, "task47"),
            (spot_pool, spot_epoch, "binance_spot:deposits", cursor, overlap, ""),
            (spot_pool, spot_epoch, "binance_spot:deposits", cursor, overlap, " task47"),
            (spot_pool, spot_epoch, "binance_spot:deposits", cursor, overlap, "x" * 129),
            (spot_pool, spot_epoch, "binance_spot:trades:BTCUSDT", cursor - timedelta(seconds=1), overlap, "task47"),
            (spot_pool, spot_epoch, "binance_spot:trades:BTCUSDT", cursor, overlap - timedelta(seconds=1), "task47"),
        )
        for args in invalid_calls:
            before = _watermark_state(cur)
            with pytest.raises(Exception):
                _advance(cur, *args)
            assert _watermark_state(cur) == before

        try:
            with pytest.raises(Exception):
                cur.execute(
                    """
                    UPDATE public.accounting_ingestion_watermarks
                       SET coordinator_revision='bypass'
                     WHERE pool_id=%s AND epoch_id=%s
                    """,
                    (futures_pool, futures_epoch),
                )
        finally:
            cur.execute("RESET ROLE")
        cur.execute(
            """
            SELECT has_table_privilege(
                       'accounting_ingest',
                       'public.accounting_ingestion_watermarks','INSERT'),
                   has_table_privilege(
                       'accounting_ingest',
                       'public.accounting_ingestion_watermarks','UPDATE'),
                   has_table_privilege(
                       'accounting_ingest',
                       'public.accounting_ingestion_watermarks','DELETE'),
                   has_table_privilege(
                       'accounting_ingest',
                       'public.accounting_ingestion_watermarks','SELECT')
            """
        )
        assert cur.fetchone() == (False, False, False, True)
        cur.execute(
            """
            SELECT has_table_privilege(
                       'accounting_coordinator',
                       'public.accounting_ingestion_watermarks','INSERT'),
                   has_table_privilege(
                       'accounting_coordinator',
                       'public.accounting_ingestion_watermarks','UPDATE'),
                   has_table_privilege(
                       'accounting_coordinator',
                       'public.accounting_ingestion_watermarks','DELETE'),
                   has_table_privilege(
                       'accounting_coordinator',
                       'public.accounting_ingestion_watermarks','SELECT')
            """
        )
        assert cur.fetchone() == (False, False, False, True)


def test_repository_watermarks_use_only_the_protected_writer() -> None:
    source = (ROOT / "ops/accounting-coordinator/repository.py").read_text()
    assert "def _advance_ingestion_watermark(" in source
    assert "SELECT * FROM public.advance_accounting_ingestion_watermark(" in source
    assert "INSERT INTO public.accounting_ingestion_watermarks" not in source


def test_repository_exposes_only_split_typed_reconciliation_methods() -> None:
    source = (ROOT / "ops/accounting-coordinator/repository.py").read_text()
    compact = " ".join(source.split())
    assert "class FuturesSettlementResult:" in source
    assert "def record_spot_reconciliation(" in source
    assert "def record_futures_reconciliation_with_settlement(" in source
    assert "def materialize_futures_source_settlement_expiry(" in source
    assert "def record_reconciliation(" not in source
    assert (
        "SELECT * FROM "
        "public.record_futures_account_reconciliation_with_settlement(" in compact
    )
    assert "public.record_spot_account_reconciliation_run(" in source
    assert "public.materialize_futures_source_settlement_expiry(" in source


def _futures_snapshot(
    cur,
    *,
    pool_id,
    epoch_id,
    wallet: str,
    unrealized: str,
    margin: str,
    fetched_at: datetime,
    payload_hash: str,
):
    cur.execute(
        """
        INSERT INTO public.venue_account_snapshots(
            pool_id,epoch_id,source_endpoint,source_event_time,fetched_at,
            coordinator_revision,raw_payload_hash,account_mode,position_mode,
            freshness_state,asset,wallet_balance,total_margin_balance,
            total_unrealized_profit,available_balance,raw_payload)
        VALUES(%s,%s,'binance_fapi_v3_account',%s,%s,'task47',%s,
               'SINGLE_ASSET','HEDGE','FRESH','USDT',%s,%s,%s,%s,'{}'::jsonb)
        RETURNING id
        """,
        (
            pool_id,
            epoch_id,
            fetched_at,
            fetched_at,
            payload_hash,
            wallet,
            margin,
            unrealized,
            wallet,
        ),
    )
    return cur.fetchone()[0]


def _reconcile_futures(
    cur,
    *,
    epoch_id,
    snapshot_id,
    expected: str,
    fetched_at: datetime,
    income_covered_through: datetime,
    authorize: bool = False,
):
    cur.execute(
        """
        SELECT *
          FROM public.record_futures_account_reconciliation_with_settlement(
            %s,'USDT','USDT',%s,%s,%s,%s,%s
          )
        """,
        (
            epoch_id,
            snapshot_id,
            expected,
            fetched_at,
            income_covered_through,
            authorize,
        ),
    )
    return cur.fetchone()


def _seed_futures_settlement_domain(cur, *, key: str):
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=1)
    income_cursor = now - timedelta(minutes=10)
    pool_id, epoch_id = _insert_watermark_domain(
        cur, key=key, kind="FUTURES", cutoff=cutoff
    )
    baseline_snapshot = _futures_snapshot(
        cur,
        pool_id=pool_id,
        epoch_id=epoch_id,
        wallet="100",
        unrealized="0",
        margin="100",
        fetched_at=cutoff,
        payload_hash=f"{key}-baseline",
    )
    cur.execute(
        """
        UPDATE public.accounting_epochs
           SET baseline_wallet=100,baseline_snapshot_id=%s,baseline_source_hash=%s
         WHERE id=%s
        """,
        (baseline_snapshot, f"{key}-baseline", epoch_id),
    )
    _advance(
        cur,
        pool_id,
        epoch_id,
        "binance_fapi_v1_income",
        income_cursor,
        cutoff,
    )
    return pool_id, epoch_id, now, cutoff, income_cursor


def test_live_futures_settlement_no_window_pending_resolution_and_expiry(
    accounting_pg,  # noqa: F811
) -> None:
    """Revision 019 owns Futures status and bounded lag-window lifecycle."""
    _, conn = accounting_pg
    with conn.cursor() as cur:
        pool_id, epoch_id, now, _, income_cursor = (
            _seed_futures_settlement_domain(cur, key="task47-settlement")
        )
        cur.execute(
            "SELECT to_regclass('public.accounting_source_settlement_windows')"
        )
        assert cur.fetchone()[0] == "accounting_source_settlement_windows"

        exact_fetched = now - timedelta(minutes=5)
        exact_snapshot = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="100",
            unrealized="2",
            margin="102",
            fetched_at=exact_fetched,
            payload_hash="snapshot-exact",
        )
        cur.execute("SET ROLE accounting_ingest")
        exact = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=exact_snapshot,
            expected="100",
            fetched_at=exact_fetched,
            income_covered_through=income_cursor,
        )
        assert exact[1:8] == ("HEALTHY", None, None, None, False, None, False)
        assert exact[8:15] == (
            100,
            100,
            0,
            102,
            102,
            0,
            "snapshot-exact",
        )
        cur.execute("RESET ROLE")
        cur.execute(
            """
            SELECT *
              FROM public._effective_futures_source_settlement_state_019(%s,%s)
            """,
            (pool_id, epoch_id),
        )
        assert cur.fetchone() == ("HEALTHY", None, None, None, False, None)
        cur.execute("SET ROLE accounting_ingest")

        lag_fetched = now - timedelta(minutes=4)
        lag_snapshot = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="101",
            unrealized="2",
            margin="103",
            fetched_at=lag_fetched,
            payload_hash="snapshot-lag",
        )
        pending = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=lag_snapshot,
            expected="100",
            fetched_at=lag_fetched,
            income_covered_through=income_cursor,
        )
        assert pending[1] == "STALE"
        assert pending[2] is not None
        assert pending[4] - pending[3] == timedelta(seconds=180)
        assert pending[5] is False
        pending_window = pending[2]
        cur.execute("RESET ROLE")
        cur.execute(
            """
            UPDATE public.accounting_source_settlement_windows settlement
               SET first_seen_at=expired.first_seen_at,
                   deadline_at=expired.first_seen_at+interval '180 seconds'
              FROM (SELECT clock_timestamp()-interval '181 seconds'
                           AS first_seen_at) expired
             WHERE settlement.id=%s
            """,
            (pending_window,),
        )
        cur.execute("SET ROLE accounting_ingest")
        expired = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=lag_snapshot,
            expected="100",
            fetched_at=lag_fetched,
            income_covered_through=income_cursor,
        )
        assert expired[1] == "BROKEN"
        assert expired[5] is True
        assert expired[7] is False
        cur.execute("RESET ROLE")
        cur.execute(
            """
            SELECT state,terminal_reconciliation_run_id IS NOT NULL
              FROM public.accounting_source_settlement_windows WHERE id=%s
            """,
            (pending_window,),
        )
        assert cur.fetchone() == ("EXPIRED", True)


def test_live_futures_settlement_rejects_forgery_and_closes_contradiction(
    accounting_pg,  # noqa: F811
) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        pool_id, epoch_id, now, _, income_cursor = (
            _seed_futures_settlement_domain(cur, key="task47-contradiction")
        )
        lag_fetched = now - timedelta(minutes=5)
        lag_snapshot = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="101",
            unrealized="2",
            margin="103",
            fetched_at=lag_fetched,
            payload_hash="contradiction-lag",
        )
        cur.execute("SET ROLE accounting_ingest")
        with pytest.raises(Exception, match="expected-wallet assertion is stale"):
            _reconcile_futures(
                cur,
                epoch_id=epoch_id,
                snapshot_id=lag_snapshot,
                expected="99",
                fetched_at=lag_fetched,
                income_covered_through=income_cursor,
            )
        with pytest.raises(Exception, match="income watermark assertion is stale"):
            _reconcile_futures(
                cur,
                epoch_id=epoch_id,
                snapshot_id=lag_snapshot,
                expected="100",
                fetched_at=lag_fetched,
                income_covered_through=income_cursor - timedelta(seconds=1),
            )
        pending = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=lag_snapshot,
            expected="100",
            fetched_at=lag_fetched,
            income_covered_through=income_cursor,
        )
        assert pending[1] == "STALE"
        pending_id = pending[2]

        contradiction_fetched = now - timedelta(minutes=4)
        contradiction_snapshot = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="101",
            unrealized="2",
            margin="104",
            fetched_at=contradiction_fetched,
            payload_hash="contradiction-margin",
        )
        broken = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=contradiction_snapshot,
            expected="100",
            fetched_at=contradiction_fetched,
            income_covered_through=income_cursor,
        )
        assert broken[1] == "BROKEN"
        assert broken[2] == pending_id
        assert broken[6] == "signed margin evidence contradicts wallet state"
        assert broken[7] is False
        cur.execute("RESET ROLE")
        cur.execute(
            """
            SELECT state,terminal_block_reason,
                   terminal_reconciliation_run_id=%s,
                   count(*) FILTER(WHERE state='PENDING') OVER()
              FROM public.accounting_source_settlement_windows
             WHERE id=%s
            """,
            (broken[0], pending_id),
        )
        assert cur.fetchone() == (
            "EXPIRED",
            "signed margin evidence contradicts wallet state",
            True,
            0,
        )


def test_live_settlement_table_rejects_nonfinite_and_blank_evidence(
    accounting_pg,  # noqa: F811
) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        pool_id, epoch_id, now, _, income_cursor = (
            _seed_futures_settlement_domain(cur, key="task47-window-constraints")
        )
        snapshot_id = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="101",
            unrealized="0",
            margin="101",
            fetched_at=now - timedelta(minutes=2),
            payload_hash="window-constraints",
        )
        cur.execute("SET ROLE accounting_ingest")
        pending = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=snapshot_id,
            expected="100",
            fetched_at=now - timedelta(minutes=2),
            income_covered_through=income_cursor,
        )
        cur.execute("RESET ROLE")
        cur.execute("BEGIN")
        for assignment in (
            "first_expected_wallet='NaN'::numeric",
            "latest_margin_difference='Infinity'::numeric",
            "first_snapshot_payload_hash=' '",
            "latest_journal_state_token=''",
        ):
            cur.execute("SAVEPOINT invalid_settlement_evidence")
            with pytest.raises(Exception):
                cur.execute(
                    "UPDATE public.accounting_source_settlement_windows SET "
                    f"{assignment} WHERE id=%s",
                    (pending[2],),
                )
            cur.execute("ROLLBACK TO SAVEPOINT invalid_settlement_evidence")
            cur.execute("RELEASE SAVEPOINT invalid_settlement_evidence")
        cur.execute("ROLLBACK")


def test_live_futures_settlement_preserves_deadline_and_resolves_exactly(
    accounting_pg,  # noqa: F811
) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        pool_id, epoch_id, now, _, income_cursor = (
            _seed_futures_settlement_domain(cur, key="task47-resolution")
        )
        cur.execute(
            "UPDATE public.accounting_pools SET eligibility_state='ELIGIBLE' "
            "WHERE id=%s",
            (pool_id,),
        )
        cur.execute(
            "UPDATE public.accounting_epochs SET state='ACTIVE' WHERE id=%s",
            (epoch_id,),
        )
        first_fetched = now - timedelta(minutes=5)
        first_snapshot = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="101",
            unrealized="2",
            margin="103",
            fetched_at=first_fetched,
            payload_hash="resolution-first",
        )
        cur.execute("SET ROLE accounting_ingest")
        first = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=first_snapshot,
            expected="100",
            fetched_at=first_fetched,
            income_covered_through=income_cursor,
        )
        second_fetched = now - timedelta(minutes=4)
        second_snapshot = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="101",
            unrealized="3",
            margin="104",
            fetched_at=second_fetched,
            payload_hash="resolution-second",
        )
        second = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=second_snapshot,
            expected="100",
            fetched_at=second_fetched,
            income_covered_through=income_cursor,
        )
        assert second[1] == "STALE"
        assert second[2:5] == first[2:5]

        exact_fetched = now - timedelta(minutes=3)
        exact_snapshot = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="100",
            unrealized="3",
            margin="103",
            fetched_at=exact_fetched,
            payload_hash="resolution-exact",
        )
        resolved = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=exact_snapshot,
            expected="100",
            fetched_at=exact_fetched,
            income_covered_through=income_cursor,
            authorize=True,
        )
        assert resolved[1] == "HEALTHY"
        assert resolved[2] == first[2]
        assert resolved[7] is True
        cur.execute("RESET ROLE")
        cur.execute(
            """
            SELECT state,deadline_at,terminal_reconciliation_run_id=%s,
                   terminal_block_reason
              FROM public.accounting_source_settlement_windows
             WHERE id=%s
            """,
            (resolved[0], first[2]),
        )
        assert cur.fetchone() == ("RESOLVED", first[4], True, None)


def test_live_split_reconciliation_hides_generic_api_and_preserves_spot(
    accounting_pg,  # noqa: F811
) -> None:
    _, conn = accounting_pg
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=1)
    with conn.cursor() as cur:
        spot_pool, spot_epoch = _insert_watermark_domain(
            cur, key="task47-spot-wrapper", kind="SPOT", cutoff=cutoff
        )
        cur.execute(
            """
            INSERT INTO public.venue_account_snapshots(
                pool_id,epoch_id,source_endpoint,source_event_time,fetched_at,
                coordinator_revision,raw_payload_hash,account_mode,
                freshness_state,asset,spot_free,spot_locked,raw_payload)
            VALUES(%s,%s,'binance_spot_v3_account',%s,%s,'task47','spot-hash',
                   'SPOT','FRESH','USDT',10,0,'{}'::jsonb)
            RETURNING id
            """,
            (spot_pool, spot_epoch, now, now),
        )
        spot_snapshot = cur.fetchone()[0]
        cur.execute("SET ROLE accounting_ingest")
        with pytest.raises(Exception):
            cur.execute(
                """
                SELECT public.record_account_reconciliation_run(
                    %s,'USDT','USDT',%s,10,10,%s,'spot-hash','HEALTHY',FALSE
                )
                """,
                (spot_epoch, spot_snapshot, now),
            )
        with pytest.raises(Exception):
            cur.execute(
                """
                SELECT public._record_account_reconciliation_run_019_legacy_inner(
                    %s,'USDT','USDT',%s,10,10,%s,'spot-hash','HEALTHY',FALSE
                )
                """,
                (spot_epoch, spot_snapshot, now),
            )
        cur.execute(
            """
            SELECT public.record_spot_account_reconciliation_run(
                %s,'USDT','USDT',%s,10,10,%s,'spot-hash','HEALTHY',FALSE
            )
            """,
            (spot_epoch, spot_snapshot, now),
        )
        assert cur.fetchone()[0] is not None
        cur.execute("RESET ROLE")


def test_live_effective_state_and_expiry_materializer_are_db_clock_owned(
    accounting_pg,  # noqa: F811
) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        pool_id, epoch_id, now, _, income_cursor = (
            _seed_futures_settlement_domain(cur, key="task47-materializer")
        )
        cur.execute(
            """
            SELECT *
              FROM public._effective_futures_source_settlement_state_019(%s,%s)
            """,
            (pool_id, epoch_id),
        )
        assert cur.fetchone() == (
            "RECONSTRUCTING",
            None,
            None,
            None,
            False,
            "reconciliation evidence missing",
        )

        lag_fetched = now - timedelta(minutes=5)
        lag_snapshot = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="101",
            unrealized="2",
            margin="103",
            fetched_at=lag_fetched,
            payload_hash="materializer-lag",
        )
        cur.execute("SET ROLE accounting_ingest")
        pending = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=lag_snapshot,
            expected="100",
            fetched_at=lag_fetched,
            income_covered_through=income_cursor,
        )
        cur.execute("RESET ROLE")
        pending_id = pending[2]
        cur.execute(
            """
            UPDATE public.accounting_source_settlement_windows settlement
               SET first_seen_at=expired.first_seen_at,
                   deadline_at=expired.first_seen_at+interval '180 seconds'
              FROM (SELECT clock_timestamp()-interval '181 seconds'
                           AS first_seen_at) expired
             WHERE settlement.id=%s
            """,
            (pending_id,),
        )
        cur.execute(
            """
            SELECT *
              FROM public._effective_futures_source_settlement_state_019(%s,%s)
            """,
            (pool_id, epoch_id),
        )
        effective = cur.fetchone()
        assert effective == (
            "EXPIRED",
            pending_id,
            effective[2],
            effective[3],
            True,
            "source settlement deadline expired",
        )

        cur.execute("SET ROLE accounting_ingest")
        cur.execute(
            """
            SELECT *
              FROM public.materialize_futures_source_settlement_expiry(%s,%s)
            """,
            (pool_id, epoch_id),
        )
        materialized = cur.fetchone()
        assert materialized[1:] == (
            "BROKEN",
            pending_id,
            effective[3],
            "source settlement deadline expired",
        )
        cur.execute(
            """
            SELECT *
              FROM public.materialize_futures_source_settlement_expiry(%s,%s)
            """,
            (pool_id, epoch_id),
        )
        assert cur.fetchone() == materialized
        cur.execute("RESET ROLE")

        cur.execute(
            """
            SELECT state,terminal_reconciliation_run_id,
                   terminal_block_reason,latest_snapshot_payload_hash
              FROM public.accounting_source_settlement_windows
             WHERE id=%s
            """,
            (pending_id,),
        )
        assert cur.fetchone() == (
            "EXPIRED",
            materialized[0],
            "source settlement deadline expired",
            "materializer-lag",
        )
        cur.execute(
            """
            SELECT count(*),min(evidence_watermark),max(evidence_watermark)
              FROM public.account_reconciliation_runs
             WHERE id=%s
            """,
            (materialized[0],),
        )
        assert cur.fetchone() == (1, "materializer-lag", "materializer-lag")


def test_live_pool_reconciliation_reader_uses_effective_expiry(
    accounting_pg,  # noqa: F811
) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        pool_id, epoch_id, now, _, income_cursor = (
            _seed_futures_settlement_domain(cur, key="task47-reader-expiry")
        )
        snapshot_id = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="101",
            unrealized="0",
            margin="101",
            fetched_at=now - timedelta(minutes=2),
            payload_hash="reader-expiry",
        )
        cur.execute("SET ROLE accounting_ingest")
        pending = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=snapshot_id,
            expected="100",
            fetched_at=now - timedelta(minutes=2),
            income_covered_through=income_cursor,
        )
        cur.execute("RESET ROLE")
        cur.execute(
            """
            UPDATE public.accounting_source_settlement_windows settlement
               SET first_seen_at=expired.first_seen_at,
                   deadline_at=expired.first_seen_at+interval '180 seconds'
              FROM (SELECT clock_timestamp()-interval '181 seconds'
                           AS first_seen_at) expired
             WHERE settlement.id=%s
            """,
            (pending[2],),
        )
        cur.execute(
            "SELECT public.read_accounting_pool_reconciliation(%s)",
            (pool_id,),
        )
        value = cur.fetchone()[0]
        assert value["status"] == "EXPIRED"
        assert value["block_reason"] == "source settlement deadline expired"
        assert value["entry_authorization_enabled"] is False


def test_live_capital_readers_fail_closed_on_effective_expiry(
    accounting_pg,  # noqa: F811
) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        pool_id, epoch_id, now, _, income_cursor = (
            _seed_futures_settlement_domain(cur, key="task47-capital-reader-expiry")
        )
        _fixed_allocation(cur, pool_id, epoch_id)
        snapshot_id = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="101",
            unrealized="0",
            margin="101",
            fetched_at=now,
            payload_hash="capital-reader-expiry",
        )
        cur.execute("SET ROLE accounting_ingest")
        pending = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=snapshot_id,
            expected="100",
            fetched_at=now,
            income_covered_through=income_cursor,
            authorize=True,
        )
        cur.execute("RESET ROLE")
        cur.execute(
            """
            UPDATE public.accounting_source_settlement_windows settlement
               SET first_seen_at=expired.first_seen_at,
                   deadline_at=expired.first_seen_at+interval '180 seconds'
              FROM (SELECT clock_timestamp()-interval '181 seconds'
                           AS first_seen_at) expired
             WHERE settlement.id=%s
            """,
            (pending[2],),
        )
        cur.execute(
            "SELECT public.read_capital_reservation_health(%s)", (pool_id,)
        )
        health = cur.fetchone()[0]
        assert health["block_reason"] == "source settlement deadline expired"
        assert len(health["strategies"]) == 1
        assert health["strategies"][0]["block_reason"] == (
            "source settlement deadline expired"
        )
        assert health["strategies"][0]["max_deployable"] is None

        cur.execute(
            """
            SELECT physical_headroom,max_deployable,block_reason
              FROM public.read_strategy_capital_snapshot(%s,'S3')
            """,
            ("task47-capital-reader-expiry",),
        )
        assert cur.fetchone() == (
            None,
            None,
            "source settlement deadline expired",
        )


def test_live_expected_wallet_matches_python_correction_and_reclassification(
    accounting_pg,  # noqa: F811
) -> None:
    ledger = _load_coordinator_module("ledger")
    reconciliation = _load_coordinator_module("reconciliation")
    _, conn = accounting_pg
    with conn.cursor() as cur:
        pool_id, epoch_id, now, _, _ = _seed_futures_settlement_domain(
            cur, key="task47-wallet-parity"
        )

        def sql_expected() -> Decimal:
            cur.execute(
                "SELECT expected_wallet FROM public._futures_expected_wallet_019(%s)",
                (epoch_id,),
            )
            return Decimal(cur.fetchone()[0])

        def oracle(events) -> Decimal:
            result = reconciliation.reconcile_futures(
                baseline_wallet=Decimal("100"),
                journal_events=events,
                observed_wallet=sql_expected(),
                unrealized_pnl=Decimal("0"),
                observed_margin_balance=sql_expected(),
            )
            return result.expected_wallet

        assert sql_expected() == oracle(()) == Decimal("100")
        cur.execute(
            """
            INSERT INTO public.venue_account_events(
                pool_id,epoch_id,source_endpoint,event_type,asset,symbol,
                venue_transaction_id,venue_identity,event_time,fetched_at,
                amount,raw_payload_hash,raw_payload)
            VALUES(%s,%s,'binance_fapi_v1_income','FUNDING_FEE','USDT',NULL,
                   'parity-income','parity-income',%s,%s,5,
                   'parity-income-hash','{}'::jsonb)
            RETURNING id
            """,
            (pool_id, epoch_id, now - timedelta(minutes=9), now),
        )
        source_id = cur.fetchone()[0]
        root_postings = [
            {
                "account_scope": "HOUSE",
                "account_key": "HOUSE/UNATTRIBUTED",
                "component": "FUNDING",
                "amount": "5",
                "currency": "USDT",
                "asset": "USDT",
            }
        ]
        cur.execute("SET ROLE accounting_ingest")
        cur.execute(
            """
            SELECT public.append_accounting_journal_event(
                %s,%s,'FUNDING','USDT','USDT',5,'venue:parity-income',NULL,
                %s,%s::jsonb)
            """,
            (
                epoch_id,
                source_id,
                now - timedelta(minutes=9),
                json.dumps(root_postings),
            ),
        )
        root_id = cur.fetchone()[0]
        cur.execute("RESET ROLE")
        root = ledger.JournalEvent(
            idempotency_key="venue:parity-income",
            event_type="FUNDING",
            currency="USDT",
            asset="USDT",
            amount=Decimal("5"),
            event_time_ms=1,
            source_identity="parity-income",
            source_payload_hash="parity-income-hash",
            postings=(
                ledger.Posting(
                    "HOUSE",
                    "HOUSE/UNATTRIBUTED",
                    "FUNDING",
                    Decimal("5"),
                    "USDT",
                    "USDT",
                ),
            ),
        )
        assert sql_expected() == oracle((root,)) == Decimal("105")

        inverse_postings = [{**root_postings[0], "amount": "-5"}]
        cur.execute("SET ROLE accounting_ingest")
        cur.execute(
            """
            SELECT public.append_accounting_journal_event(
                %s,NULL,'CORRECTION','USDT','USDT',-5,
                'correction:parity-income',%s,%s,%s::jsonb)
            """,
            (
                epoch_id,
                root_id,
                now - timedelta(minutes=8),
                json.dumps(inverse_postings),
            ),
        )
        inverse_id = cur.fetchone()[0]
        cur.execute("RESET ROLE")
        inverse = ledger.compensate_event(
            root, identity="parity-income", event_time_ms=2
        )
        assert sql_expected() == oracle((root, inverse)) == Decimal("100")

        cur.execute("SET ROLE accounting_ingest")
        cur.execute(
            """
            SELECT public.append_accounting_journal_event(
                %s,NULL,'CORRECTION','USDT','USDT',5,
                'correction:parity-income-restore',%s,%s,%s::jsonb)
            """,
            (
                epoch_id,
                inverse_id,
                now - timedelta(minutes=7),
                json.dumps(root_postings),
            ),
        )
        cur.fetchone()
        cur.execute("RESET ROLE")
        restored = ledger.compensate_event(
            inverse, identity="parity-income-restore", event_time_ms=3
        )
        assert sql_expected() == oracle((root, inverse, restored)) == Decimal("105")

        attribution_postings = [
            {
                "account_scope": "HOUSE",
                "account_key": "HOUSE/UNATTRIBUTED",
                "component": "FUNDING",
                "amount": "-5",
                "currency": "USDT",
                "asset": "USDT",
            },
            {
                "account_scope": "STRATEGY",
                "account_key": "S3",
                "component": "FUNDING",
                "amount": "5",
                "currency": "USDT",
                "asset": "USDT",
            },
        ]
        cur.execute("SET ROLE accounting_ingest")
        cur.execute(
            """
            SELECT public.append_strategy_attribution_event(%s,%s,%s,%s::jsonb)
            """,
            (
                epoch_id,
                root_id,
                "attribution:parity-income",
                json.dumps(attribution_postings),
            ),
        )
        cur.fetchone()
        cur.execute("RESET ROLE")
        attribution = ledger.JournalEvent(
            idempotency_key="attribution:parity-income",
            event_type="FUNDING",
            currency="USDT",
            asset="USDT",
            amount=Decimal("0"),
            event_time_ms=4,
            reclassifies_identity=root.idempotency_key,
            postings=(
                ledger.Posting(
                    "HOUSE",
                    "HOUSE/UNATTRIBUTED",
                    "FUNDING",
                    Decimal("-5"),
                    "USDT",
                    "USDT",
                ),
                ledger.Posting(
                    "STRATEGY",
                    "S3",
                    "FUNDING",
                    Decimal("5"),
                    "USDT",
                    "USDT",
                ),
            ),
        )
        assert sql_expected() == oracle(
            (root, inverse, restored, attribution)
        ) == Decimal("105")


def test_live_revision_019_empty_downgrade_restores_legacy_api_and_acl(
    accounting_pg,  # noqa: F811
) -> None:
    name, conn = accounting_pg
    first = _manager_alembic(name, "downgrade 018_epoch_owned_progress")
    assert first.returncode == 0, first.stdout + first.stderr
    with conn.cursor() as cur:
        cur.execute("SELECT version_num FROM public.alembic_version")
        assert cur.fetchone() == ("018_epoch_owned_progress",)
        cur.execute(
            """
            SELECT pg_catalog.to_regprocedure(
                     'public.record_account_reconciliation_run(uuid,text,text,bigint,'
                     'numeric,numeric,timestamptz,text,text,boolean)') IS NOT NULL,
                   pg_catalog.to_regprocedure(
                     'public.record_spot_account_reconciliation_run(uuid,text,text,'
                     'bigint,numeric,numeric,timestamptz,text,text,boolean)') IS NULL,
                   pg_catalog.to_regprocedure(
                     'public.record_futures_account_reconciliation_with_settlement('
                     'uuid,text,text,bigint,numeric,timestamptz,timestamptz,boolean)')
                     IS NULL,
                   pg_catalog.to_regprocedure(
                     'public.materialize_futures_source_settlement_expiry(uuid,uuid)')
                     IS NULL,
                   pg_catalog.to_regclass(
                     'public.accounting_source_settlement_windows') IS NULL,
                   has_table_privilege(
                     'accounting_ingest','public.accounting_ingestion_watermarks',
                     'SELECT,INSERT,UPDATE')
            """
        )
        assert cur.fetchone() == (True, True, True, True, True, True)
        cur.execute(
            """
            SELECT procedure.oid::regprocedure::text,
                   pg_get_functiondef(procedure.oid),
                   pg_get_userbyid(procedure.proowner),procedure.proacl::text
              FROM pg_proc procedure
             WHERE procedure.oid=ANY(ARRAY[
               'public.record_account_reconciliation_run(uuid,text,text,bigint,'
               'numeric,numeric,timestamptz,text,text,boolean)'::regprocedure::oid,
               'public.read_accounting_pool_reconciliation(uuid)'::regprocedure::oid,
               'public.read_capital_reservation_health(uuid)'::regprocedure::oid,
               'public.read_strategy_capital_snapshot(text,text)'::regprocedure::oid])
             ORDER BY procedure.oid::regprocedure::text
            """
        )
        legacy_catalog = tuple(cur.fetchall())
        cur.execute(
            """
            SELECT pg_get_userbyid(class.relowner),class.relacl::text
              FROM pg_class class
             WHERE class.oid='public.accounting_ingestion_watermarks'::regclass
            """
        )
        legacy_watermark_acl = cur.fetchone()
    upgraded = _manager_alembic(name, "upgrade head")
    assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr
    second = _manager_alembic(name, "downgrade 018_epoch_owned_progress")
    assert second.returncode == 0, second.stdout + second.stderr
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT procedure.oid::regprocedure::text,
                   pg_get_functiondef(procedure.oid),
                   pg_get_userbyid(procedure.proowner),procedure.proacl::text
              FROM pg_proc procedure
             WHERE procedure.oid=ANY(ARRAY[
               'public.record_account_reconciliation_run(uuid,text,text,bigint,'
               'numeric,numeric,timestamptz,text,text,boolean)'::regprocedure::oid,
               'public.read_accounting_pool_reconciliation(uuid)'::regprocedure::oid,
               'public.read_capital_reservation_health(uuid)'::regprocedure::oid,
               'public.read_strategy_capital_snapshot(text,text)'::regprocedure::oid])
             ORDER BY procedure.oid::regprocedure::text
            """
        )
        assert tuple(cur.fetchall()) == legacy_catalog
        cur.execute(
            """
            SELECT pg_get_userbyid(class.relowner),class.relacl::text
              FROM pg_class class
             WHERE class.oid='public.accounting_ingestion_watermarks'::regclass
            """
        )
        assert cur.fetchone() == legacy_watermark_acl


def test_live_revision_019_downgrade_refuses_settlement_evidence(
    accounting_pg,  # noqa: F811
) -> None:
    name, conn = accounting_pg
    with conn.cursor() as cur:
        pool_id, epoch_id, now, _, income_cursor = (
            _seed_futures_settlement_domain(cur, key="task47-downgrade-refusal")
        )
        snapshot_id = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="101",
            unrealized="0",
            margin="101",
            fetched_at=now - timedelta(minutes=2),
            payload_hash="downgrade-refusal",
        )
        cur.execute("SET ROLE accounting_ingest")
        result = _reconcile_futures(
            cur,
            epoch_id=epoch_id,
            snapshot_id=snapshot_id,
            expected="100",
            fetched_at=now - timedelta(minutes=2),
            income_covered_through=income_cursor,
        )
        assert result[1] == "STALE"
        cur.execute("RESET ROLE")
    refused = _manager_alembic(name, "downgrade 018_epoch_owned_progress")
    assert refused.returncode != 0
    assert "refusing downgrade 019: settlement evidence exists" in (
        refused.stdout + refused.stderr
    )
    with conn.cursor() as cur:
        cur.execute("SELECT version_num FROM public.alembic_version")
        assert cur.fetchone() == ("019_accounting_source_settlement",)
        cur.execute(
            "SELECT state FROM public.accounting_source_settlement_windows WHERE id=%s",
            (result[2],),
        )
        assert cur.fetchone() == ("PENDING",)


def test_live_two_coordinators_serialize_and_replay_identical_settlement(
    accounting_pg,  # noqa: F811
) -> None:
    psycopg2 = pytest.importorskip("psycopg2")
    _, admin = accounting_pg
    with admin.cursor() as cur:
        pool_id, epoch_id, now, _, income_cursor = (
            _seed_futures_settlement_domain(cur, key="task47-two-coordinators")
        )
        snapshot_id = _futures_snapshot(
            cur,
            pool_id=pool_id,
            epoch_id=epoch_id,
            wallet="101",
            unrealized="0",
            margin="101",
            fetched_at=now - timedelta(minutes=2),
            payload_hash="two-coordinators",
        )
    params = admin.get_dsn_parameters()

    def connect():
        connection = psycopg2.connect(
            host=params["host"],
            port=params["port"],
            dbname=params["dbname"],
            user=params["user"],
            password="accounting-schema-gate",
            connect_timeout=10,
        )
        connection.autocommit = False
        return connection

    first_conn = connect()
    second_conn = connect()
    entered = Event()

    def second_call():
        with second_conn.cursor() as cur:
            cur.execute("SET ROLE accounting_ingest")
            entered.set()
            value = _reconcile_futures(
                cur,
                epoch_id=epoch_id,
                snapshot_id=snapshot_id,
                expected="100",
                fetched_at=now - timedelta(minutes=2),
                income_covered_through=income_cursor,
            )
        second_conn.commit()
        return value

    try:
        with first_conn.cursor() as cur:
            cur.execute("SET ROLE accounting_ingest")
            first = _reconcile_futures(
                cur,
                epoch_id=epoch_id,
                snapshot_id=snapshot_id,
                expected="100",
                fetched_at=now - timedelta(minutes=2),
                income_covered_through=income_cursor,
            )
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(second_call)
            assert entered.wait(timeout=2)
            time.sleep(0.25)
            assert future.done() is False
            first_conn.commit()
            second = future.result(timeout=5)
        assert second[0] == first[0]
        assert second[2] == first[2]
        with admin.cursor() as cur:
            cur.execute(
                """
                SELECT count(*) FROM public.account_reconciliation_runs
                 WHERE epoch_id=%s AND operation_kind='RECONCILIATION'
                """,
                (epoch_id,),
            )
            assert cur.fetchone() == (1,)
            cur.execute(
                """
                SELECT count(*) FROM public.accounting_source_settlement_windows
                 WHERE pool_id=%s AND epoch_id=%s AND state='PENDING'
                """,
                (pool_id, epoch_id),
            )
            assert cur.fetchone() == (1,)
    finally:
        first_conn.rollback()
        second_conn.rollback()
        first_conn.close()
        second_conn.close()


def test_live_journal_writer_and_reconciliation_serialize_in_both_orders(
    accounting_pg,  # noqa: F811
) -> None:
    psycopg2 = pytest.importorskip("psycopg2")
    _, admin = accounting_pg
    params = admin.get_dsn_parameters()

    def connect():
        connection = psycopg2.connect(
            host=params["host"],
            port=params["port"],
            dbname=params["dbname"],
            user=params["user"],
            password="accounting-schema-gate",
            connect_timeout=10,
        )
        connection.autocommit = False
        return connection

    def source_event(cur, pool_id, epoch_id, identity, event_time):
        cur.execute(
            """
            INSERT INTO public.venue_account_events(
                pool_id,epoch_id,source_endpoint,event_type,asset,symbol,
                venue_transaction_id,venue_identity,event_time,fetched_at,
                amount,raw_payload_hash,raw_payload)
            VALUES(%s,%s,'binance_fapi_v1_income','FUNDING_FEE','USDT',NULL,
                   %s,%s,%s,%s,5,%s,'{}'::jsonb)
            RETURNING id
            """,
            (
                pool_id,
                epoch_id,
                identity,
                identity,
                event_time,
                event_time,
                f"hash-{identity}",
            ),
        )
        return cur.fetchone()[0]

    def append_income(cur, epoch_id, event_id, identity, event_time):
        postings = json.dumps(
            [
                {
                    "account_scope": "HOUSE",
                    "account_key": "HOUSE/UNATTRIBUTED",
                    "component": "FUNDING",
                    "amount": "5",
                    "currency": "USDT",
                    "asset": "USDT",
                }
            ]
        )
        cur.execute(
            """
            SELECT public.append_accounting_journal_event(
                %s,%s,'FUNDING','USDT','USDT',5,%s,NULL,%s,%s::jsonb)
            """,
            (epoch_id, event_id, f"venue:{identity}", event_time, postings),
        )
        return cur.fetchone()[0]

    with admin.cursor() as cur:
        pool_a, epoch_a, now_a, _, cursor_a = _seed_futures_settlement_domain(
            cur, key="task47-journal-first"
        )
        snapshot_a = _futures_snapshot(
            cur,
            pool_id=pool_a,
            epoch_id=epoch_a,
            wallet="105",
            unrealized="0",
            margin="105",
            fetched_at=now_a - timedelta(minutes=2),
            payload_hash="journal-first-snapshot",
        )
        event_a = source_event(
            cur, pool_a, epoch_a, "journal-first-income", now_a - timedelta(minutes=3)
        )

    journal_conn = connect()
    reconcile_conn = connect()
    entered = Event()

    def stale_reconcile():
        with reconcile_conn.cursor() as cur:
            cur.execute("SET ROLE accounting_ingest")
            entered.set()
            _reconcile_futures(
                cur,
                epoch_id=epoch_a,
                snapshot_id=snapshot_a,
                expected="100",
                fetched_at=now_a - timedelta(minutes=2),
                income_covered_through=cursor_a,
            )

    try:
        with journal_conn.cursor() as cur:
            cur.execute("SET ROLE accounting_ingest")
            append_income(
                cur,
                epoch_a,
                event_a,
                "journal-first-income",
                now_a - timedelta(minutes=3),
            )
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(stale_reconcile)
            assert entered.wait(timeout=2)
            time.sleep(0.25)
            assert future.done() is False
            journal_conn.commit()
            with pytest.raises(Exception, match="expected-wallet assertion is stale"):
                future.result(timeout=5)
        reconcile_conn.rollback()
        with reconcile_conn.cursor() as cur:
            cur.execute("SET ROLE accounting_ingest")
            healthy = _reconcile_futures(
                cur,
                epoch_id=epoch_a,
                snapshot_id=snapshot_a,
                expected="105",
                fetched_at=now_a - timedelta(minutes=2),
                income_covered_through=cursor_a,
            )
            assert healthy[1] == "HEALTHY"
        reconcile_conn.commit()
    finally:
        journal_conn.rollback()
        reconcile_conn.rollback()
        journal_conn.close()
        reconcile_conn.close()

    with admin.cursor() as cur:
        pool_b, epoch_b, now_b, _, cursor_b = _seed_futures_settlement_domain(
            cur, key="task47-reconciliation-first"
        )
        snapshot_b = _futures_snapshot(
            cur,
            pool_id=pool_b,
            epoch_id=epoch_b,
            wallet="100",
            unrealized="0",
            margin="100",
            fetched_at=now_b - timedelta(minutes=2),
            payload_hash="reconciliation-first-snapshot",
        )
        event_b = source_event(
            cur,
            pool_b,
            epoch_b,
            "reconciliation-first-income",
            now_b - timedelta(minutes=3),
        )

    reconcile_conn = connect()
    journal_conn = connect()
    entered = Event()

    def blocked_append():
        with journal_conn.cursor() as cur:
            cur.execute("SET ROLE accounting_ingest")
            entered.set()
            value = append_income(
                cur,
                epoch_b,
                event_b,
                "reconciliation-first-income",
                now_b - timedelta(minutes=3),
            )
        journal_conn.commit()
        return value

    try:
        with reconcile_conn.cursor() as cur:
            cur.execute("SET ROLE accounting_ingest")
            healthy = _reconcile_futures(
                cur,
                epoch_id=epoch_b,
                snapshot_id=snapshot_b,
                expected="100",
                fetched_at=now_b - timedelta(minutes=2),
                income_covered_through=cursor_b,
            )
            assert healthy[1] == "HEALTHY"
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(blocked_append)
            assert entered.wait(timeout=2)
            time.sleep(0.25)
            assert future.done() is False
            reconcile_conn.commit()
            assert future.result(timeout=5) is not None
        with reconcile_conn.cursor() as cur:
            cur.execute("SET ROLE accounting_ingest")
            pending = _reconcile_futures(
                cur,
                epoch_id=epoch_b,
                snapshot_id=snapshot_b,
                expected="105",
                fetched_at=now_b - timedelta(minutes=2),
                income_covered_through=cursor_b,
            )
            assert pending[1] == "STALE"
            assert pending[2] is not None
        reconcile_conn.commit()
    finally:
        reconcile_conn.rollback()
        journal_conn.rollback()
        reconcile_conn.close()
        journal_conn.close()
