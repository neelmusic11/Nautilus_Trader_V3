"""Revision-019 source-settlement authority contracts."""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tests.accounting.test_011_accounting_observation import accounting_pg  # noqa: F401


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
