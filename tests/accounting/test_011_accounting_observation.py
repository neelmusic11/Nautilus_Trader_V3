"""Contracts for Alembic 011's Phase-1 observation-only accounting schema."""
from __future__ import annotations

from decimal import Decimal
import os
from pathlib import Path
import re
import time
import uuid

import pytest

from tests.test_initdb_replay import (
    IMAGE,
    INIT_DIR,
    MANAGER_IMAGE,
    _BOOT_TIMEOUT_S,
    _INIT_DONE_MARKER,
    _docker,
    _logs,
    _require_docker_and_image,
    _require_manager_image,
)


ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "alembic/versions/011_accounting_observation.py"
GRANTS = ROOT / "scripts/role-separation-grants.sql"
TABLES = {
    "accounting_pools",
    "accounting_epochs",
    "venue_account_snapshots",
    "venue_account_events",
    "accounting_ingestion_watermarks",
}


def _migration() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _compact(text: str) -> str:
    return re.sub(r"\s+", " ", text).lower()


def test_revision_011_is_the_single_head_and_creates_only_phase1_tables() -> None:
    sql = _migration()
    assert 'revision = "011_accounting_observation"' in sql
    assert 'down_revision = "010_drop_order_attempts_cluster"' in sql
    assert set(re.findall(r'op\.create_table\(\s*"([^"]+)"', sql)) == TABLES
    forbidden = {
        "accounting_settings", "accounting_cash_movements",
        "strategy_order_intents", "strategy_position_claims",
        "strategy_capital_accounts", "accounting_reset_operations",
        "accounting_journal_events", "accounting_postings",
        "account_reconciliation_runs", "capital_reservations",
    }
    assert not (forbidden & set(re.findall(r'op\.create_table\(\s*"([^"]+)"', sql)))


def test_schema_has_pool_epoch_event_and_decimal_invariants() -> None:
    sql = _migration()
    compact = _compact(sql)
    assert "uq_accounting_pool_identity" in compact
    assert "uq_accounting_epochs_one_open_per_pool" in compact
    assert "postgresql_where=sa.text(\"state <> 'closed'\")" in compact
    assert "uq_venue_account_event_identity" in compact
    assert "uq_accounting_epoch_id_pool" in compact
    assert "fk_venue_account_snapshots_epoch_pool" in compact
    assert "fk_venue_account_events_epoch_pool" in compact
    assert '"baseline_snapshot_id", "pool_id"' in compact
    assert "uq_venue_account_snapshot_source_hash" not in compact
    assert "numeric(38, 18)" in compact
    assert "reconstructing" in compact
    assert "source_event_time" in compact and "fetched_at" in compact
    assert "raw_payload_hash" in compact and "coordinator_revision" in compact
    assert "account_mode" in compact and "freshness_state" in compact


def test_epoch_provenance_and_raw_evidence_are_database_immutable() -> None:
    compact = _compact(_migration())
    assert "protect_accounting_epoch_provenance" in compact
    for field in (
        "pool_id", "cutoff_at", "is_reconstructed", "reconstruction_method",
        "baseline_wallet", "baseline_snapshot_id", "baseline_source_hash",
    ):
        assert field in compact
    assert "protect_accounting_append_only_evidence" in compact
    assert "tg_op in ('update', 'delete')" in compact
    assert "venue_account_snapshots" in compact and "venue_account_events" in compact
    assert "accounting epoch baseline does not match signed snapshot evidence" in compact
    assert "snapshot.spot_free + snapshot.spot_locked" in compact
    assert "protect_accounting_pool_identity" in compact


def test_approved_epoch_bootstrap_is_fixed_privileged_and_has_no_seeded_wallet() -> None:
    sql = _migration()
    compact = _compact(sql)
    assert "ensure_approved_accounting_epoch" in compact
    assert "security definer" in compact
    assert "set search_path = pg_catalog, public" in compact
    assert "2026-10-22 19:11:53+00" in compact
    assert "venue_income_replay" in compact
    assert "revoke all on function public.ensure_approved_accounting_epoch(uuid) from public" in compact
    assert "grant execute on function public.ensure_approved_accounting_epoch(uuid) to accounting_coordinator" in compact
    assert not re.search(r"baseline_wallet[^\n]*(?:400|5000)", sql, re.I)
    assert "op.bulk_insert" not in sql


def test_roles_and_explicit_revokes_are_least_privilege() -> None:
    compact = _compact(_migration())
    for role in (
        "accounting_owner", "accounting_ingest", "accounting_reader",
    ):
        assert f"create role {role} nologin noinherit nosuperuser" in compact
    for role in ("accounting_coordinator", "accounting_manager"):
        assert f"create role {role} nologin inherit nosuperuser" in compact
    assert "refusing migration 011: accounting role names pre-exist" in compact
    assert "grant accounting_ingest to accounting_coordinator" in compact
    assert "grant accounting_reader to accounting_manager" not in compact
    assert "grant accounting_reader to accounting_coordinator" in compact
    for table in TABLES:
        assert f'"{table}"' in compact
    assert 'from public, strategy_user, marketdata_reader' in compact
    for sequence in ("venue_account_snapshots_id_seq", "venue_account_events_id_seq"):
        assert f'"{sequence}"' in compact
    assert 'from public, strategy_user, marketdata_reader' in compact
    assert "grant update (account_mode, position_mode, eligibility_state, ineligibility_reason, updated_at)" in compact
    assert "grant select on table public.accounting_epochs to accounting_ingest" in compact
    assert "grant select, insert, update on table public.accounting_epochs" not in compact
    assert "grant delete" not in compact
    assert "grant insert, update, delete" not in compact


def test_role_separation_workflow_adds_named_manager_and_relay_reads() -> None:
    compact = _compact(GRANTS.read_text(encoding="utf-8"))
    assert "accounting_coordinator" in compact
    assert "accounting_manager" in compact
    assert "grant select on accounting_pools, accounting_epochs, venue_account_snapshots, venue_account_events, accounting_ingestion_watermarks to relay_rw" in compact
    assert "grant accounting_reader to accounting_coordinator" in compact
    assert "revoke accounting_reader from accounting_manager" in compact
    assert "grant accounting_ingest to accounting_coordinator" in compact
    assert "accounting" not in " ".join(
        re.findall(r"grant (?:insert|update|delete)[^;]* to strategy_user", compact)
    )


def test_role_separation_grants_exact_fill_read_only_to_coordinator() -> None:
    compact = _compact(GRANTS.read_text(encoding="utf-8"))
    migration = _compact(_migration())
    assert "grant select on order_events to accounting_coordinator" in compact
    assert "grant select on order_events to accounting_reader" not in compact
    assert "grant select on order_events to accounting_manager" not in compact
    assert "grant select on order_events to relay_rw" not in compact
    assert "revoke select on table public.order_events from accounting_coordinator" in migration


def test_downgrade_is_empty_only_and_refuses_to_erase_evidence() -> None:
    compact = _compact(_migration())
    assert "refusing downgrade 011: accounting evidence exists" in compact
    for table in TABLES:
        assert f"exists (select 1 from public.{table} limit 1)" in compact
    assert "errcode = '55000'" in compact
    assert compact.index("drop function public.ensure_approved_accounting_epoch(uuid)") < compact.index(
        'op.drop_table("accounting_epochs"'
    )


def _mapped_port(name: str) -> str:
    return _docker(
        "inspect", "-f",
        '{{(index (index .NetworkSettings.Ports "5432/tcp") 0).HostPort}}', name,
    ).stdout.strip()


def _manager_alembic(name: str, revision: str):
    dsn = "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:5432/nt_trading"
    return _docker(
        "run", "--rm", "--network", f"container:{name}",
        "-e", f"TRADING_OPS_DSN={dsn}",
        "-e", "TRADING_OPS_DSN_FILE=", "-e", "POSTGRES_DSN_FILE=",
        "-v", f"{ROOT / 'alembic'}:/app/alembic:ro",
        "-v", f"{ROOT / 'nui/sdk'}:/app/sdk:ro",
        "--entrypoint", "sh", MANAGER_IMAGE,
        "-c", f"alembic -c /app/alembic/alembic.ini {revision}", timeout=120,
    )


def test_live_upgrade_refuses_hostile_preexisting_accounting_role() -> None:
    _require_docker_and_image()
    _require_manager_image()
    name = f"nt-accounting-011-hostile-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    _docker("rm", "-f", "-v", name)
    start = time.time()
    try:
        run = _docker(
            "run", "-d", "--name", name,
            "--label", "codex.accounting-schema-test=true",
            "-e", "POSTGRES_DB=nt_trading", "-e", "POSTGRES_USER=nt_trading_ops",
            "-e", "POSTGRES_PASSWORD=accounting-schema-gate",
            "-e", "PGDATA=/var/lib/postgresql/data/pgdata",
            "--tmpfs", "/var/lib/postgresql/data",
            "-v", f"{INIT_DIR}:/docker-entrypoint-initdb.d:ro", IMAGE, "postgres",
        )
        assert run.returncode == 0, run.stderr
        outcome = "timeout"
        while time.time() - start < _BOOT_TIMEOUT_S:
            if _docker("inspect", "-f", "{{.State.Status}}", name).stdout.strip() == "exited":
                outcome = "exited"
                break
            if (_docker("exec", name, "pg_isready", "-U", "nt_trading_ops", "-d", "nt_trading").returncode == 0
                    and _INIT_DONE_MARKER in _logs(name)):
                outcome = "init_ok"
                break
            time.sleep(2)
        assert outcome == "init_ok", "\n".join(_logs(name).splitlines()[-30:])
        hostile = _docker(
            "exec", name, "psql", "-v", "ON_ERROR_STOP=1", "-U", "nt_trading_ops",
            "-d", "nt_trading", "-c",
            "CREATE ROLE accounting_owner NOLOGIN NOINHERIT; "
            "GRANT pg_signal_backend TO accounting_owner;",
        )
        assert hostile.returncode == 0, hostile.stdout + hostile.stderr
        upgraded = _manager_alembic(name, "upgrade head")
        assert upgraded.returncode != 0
        output = upgraded.stdout + upgraded.stderr
        assert "refusing migration 011: accounting role names pre-exist" in output
        catalog = _docker(
            "exec", name, "psql", "-U", "nt_trading_ops", "-d", "nt_trading",
            "-At", "-c",
            "SELECT version_num FROM alembic_version; "
            "SELECT count(*) FROM pg_tables WHERE schemaname='public' AND "
            "tablename LIKE 'accounting_%' OR tablename LIKE 'venue_account_%'; "
            "SELECT pg_has_role('accounting_owner','pg_signal_backend','MEMBER');",
        )
        assert catalog.returncode == 0, catalog.stderr
        assert catalog.stdout.strip().splitlines() == [
            "001_baseline", "0", "t"
        ]
    finally:
        _docker("rm", "-f", "-v", name)


@pytest.fixture
def accounting_pg():
    _require_docker_and_image()
    _require_manager_image()
    psycopg2 = pytest.importorskip("psycopg2")
    name = f"nt-accounting-011-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    _docker("rm", "-f", "-v", name)
    start = time.time()
    try:
        run = _docker(
            "run", "-d", "--name", name,
            "--label", "codex.accounting-schema-test=true",
            "-e", "POSTGRES_DB=nt_trading", "-e", "POSTGRES_USER=nt_trading_ops",
            "-e", "POSTGRES_PASSWORD=accounting-schema-gate",
            "-e", "PGDATA=/var/lib/postgresql/data/pgdata",
            "--tmpfs", "/var/lib/postgresql/data", "-p", "127.0.0.1::5432",
            "-v", f"{INIT_DIR}:/docker-entrypoint-initdb.d:ro", IMAGE, "postgres",
        )
        assert run.returncode == 0, run.stderr
        outcome = "timeout"
        while time.time() - start < _BOOT_TIMEOUT_S:
            if _docker("inspect", "-f", "{{.State.Status}}", name).stdout.strip() == "exited":
                outcome = "exited"
                break
            if (_docker("exec", name, "pg_isready", "-U", "nt_trading_ops", "-d", "nt_trading").returncode == 0
                    and _INIT_DONE_MARKER in _logs(name)):
                outcome = "init_ok"
                break
            time.sleep(2)
        assert outcome == "init_ok", "\n".join(_logs(name).splitlines()[-30:])
        upgraded = _manager_alembic(name, "upgrade head")
        assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr
        # subprocess wrapper cannot provide stdin; copy and execute the workflow.
        copied = _docker("cp", str(GRANTS), f"{name}:/tmp/role-separation-grants.sql")
        assert copied.returncode == 0, copied.stderr
        apply_grants = _docker(
            "exec", name, "psql", "-v", "ON_ERROR_STOP=1", "-U", "nt_trading_ops",
            "-d", "nt_trading", "-f", "/tmp/role-separation-grants.sql",
        )
        assert apply_grants.returncode == 0, apply_grants.stdout + apply_grants.stderr
        port = _mapped_port(name)
        conn = psycopg2.connect(
            f"postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:{port}/nt_trading",
            connect_timeout=10,
        )
        conn.autocommit = True
        yield name, conn
        conn.close()
    finally:
        _docker("rm", "-f", "-v", name)


def _insert_pool(cur, key: str, kind: str = "FUTURES"):
    mode = "SINGLE_ASSET" if kind == "FUTURES" else "SPOT"
    cur.execute(
        "INSERT INTO accounting_pools "
        "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,eligibility_state) "
        "VALUES (%s,'BINANCE',%s,%s,'USDT',%s,'RECONSTRUCTING') RETURNING id",
        (key, f"acct-{key}", kind, mode),
    )
    return cur.fetchone()[0]


def _insert_epoch(cur, pool_id):
    cur.execute(
        "SELECT public.initialize_accounting_risk_timezone('UTC')"
    )
    cur.execute(
        "INSERT INTO accounting_epochs "
        "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,"
        "risk_timezone,actor,reason) "
        "VALUES (%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY',"
        "'2026-10-22 19:11:53+00','UTC','schema-test','approved cutoff') RETURNING id",
        (pool_id,),
    )
    return cur.fetchone()[0]


def _insert_snapshot(
    cur,
    pool_id,
    epoch_id,
    *,
    payload_hash: str = "snapshot-hash",
    fetched_at: str = "2026-10-22 19:12:01+00",
    wallet: Decimal | None = Decimal("123.123456789012345678"),
    spot_free: Decimal | None = None,
    spot_locked: Decimal | None = None,
):
    cur.execute(
        "INSERT INTO venue_account_snapshots "
        "(pool_id,epoch_id,source_endpoint,source_event_time,fetched_at,"
        "coordinator_revision,raw_payload_hash,account_mode,position_mode,"
        "freshness_state,asset,wallet_balance,total_margin_balance,"
        "total_unrealized_profit,available_balance,spot_free,spot_locked,raw_payload) "
        "VALUES (%s,%s,'/fapi/v2/account','2026-10-22 19:12:00+00',%s,"
        "'test-rev',%s,'SINGLE_ASSET','HEDGE','RECONSTRUCTING','USDT',"
        "%s,125.000000000000000001,-0.000000000000000001,"
        "100.123456789012345678,%s,%s,'{}') RETURNING id",
        (pool_id, epoch_id, fetched_at, payload_hash, wallet, spot_free, spot_locked),
    )
    return cur.fetchone()[0]


def test_live_rejects_cross_pool_epoch_and_baseline_links(accounting_pg) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        futures_id = _insert_pool(cur, "cross-futures")
        spot_id = _insert_pool(cur, "cross-spot", "SPOT")
        epoch_id = _insert_epoch(cur, futures_id)
        with pytest.raises(Exception):
            _insert_snapshot(cur, spot_id, epoch_id)
        with pytest.raises(Exception):
            cur.execute(
                "INSERT INTO venue_account_events "
                "(pool_id,epoch_id,source_endpoint,event_type,asset,venue_identity,"
                "event_time,fetched_at,amount,raw_payload_hash,raw_payload) VALUES "
                "(%s,%s,'/fapi/v1/income','COMMISSION','USDT','cross-event',"
                "clock_timestamp(),clock_timestamp(),-0.1,'cross-hash','{}')",
                (spot_id, epoch_id),
            )
        spot_epoch_id = _insert_epoch(cur, spot_id)
        spot_snapshot_id = _insert_snapshot(
            cur, spot_id, spot_epoch_id, wallet=None,
            spot_free=Decimal("5.000000000000000001"),
            spot_locked=Decimal("1.000000000000000001"),
        )
        with pytest.raises(Exception):
            cur.execute(
                "UPDATE accounting_epochs SET baseline_wallet=6.000000000000000002, "
                "baseline_snapshot_id=%s, baseline_source_hash='snapshot-hash' WHERE id=%s",
                (spot_snapshot_id, epoch_id),
            )


def test_live_validates_exact_baseline_snapshot_evidence(accounting_pg) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        pool_id = _insert_pool(cur, "baseline-futures")
        epoch_id = _insert_epoch(cur, pool_id)
        snapshot_id = _insert_snapshot(cur, pool_id, epoch_id)
        with pytest.raises(Exception):
            cur.execute(
                "UPDATE accounting_epochs SET baseline_wallet=999, "
                "baseline_snapshot_id=%s, baseline_source_hash='snapshot-hash' WHERE id=%s",
                (snapshot_id, epoch_id),
            )
        with pytest.raises(Exception):
            cur.execute(
                "UPDATE accounting_epochs SET baseline_wallet=123.123456789012345678, "
                "baseline_snapshot_id=%s, baseline_source_hash='fabricated' WHERE id=%s",
                (snapshot_id, epoch_id),
            )
        cur.execute(
            "UPDATE accounting_epochs SET baseline_wallet=123.123456789012345678, "
            "baseline_snapshot_id=%s, baseline_source_hash='snapshot-hash' WHERE id=%s",
            (snapshot_id, epoch_id),
        )
        cur.execute("SELECT baseline_wallet::text FROM accounting_epochs WHERE id=%s", (epoch_id,))
        assert cur.fetchone()[0] == "123.123456789012345678"

        spot_id = _insert_pool(cur, "baseline-spot", "SPOT")
        spot_epoch_id = _insert_epoch(cur, spot_id)
        spot_snapshot_id = _insert_snapshot(
            cur, spot_id, spot_epoch_id, wallet=None,
            spot_free=Decimal("12.000000000000000001"),
            spot_locked=Decimal("0.000000000000000002"),
        )
        cur.execute(
            "UPDATE accounting_epochs SET baseline_wallet=12.000000000000000003, "
            "baseline_snapshot_id=%s, baseline_source_hash='snapshot-hash' WHERE id=%s",
            (spot_snapshot_id, spot_epoch_id),
        )
        missing_id = _insert_pool(cur, "baseline-spot-missing", "SPOT")
        missing_epoch_id = _insert_epoch(cur, missing_id)
        missing_snapshot_id = _insert_snapshot(
            cur, missing_id, missing_epoch_id, wallet=None,
            spot_free=Decimal("12.0"), spot_locked=None,
        )
        with pytest.raises(Exception):
            cur.execute(
                "UPDATE accounting_epochs SET baseline_wallet=12, baseline_snapshot_id=%s, "
                "baseline_source_hash='snapshot-hash' WHERE id=%s",
                (missing_snapshot_id, missing_epoch_id),
            )


def test_live_marketdata_reader_has_no_accounting_privileges(accounting_pg) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        for table in TABLES:
            cur.execute("SELECT has_table_privilege('marketdata_reader', %s, 'SELECT')", (table,))
            assert cur.fetchone()[0] is False
        for sequence in ("venue_account_snapshots_id_seq", "venue_account_events_id_seq"):
            cur.execute("SELECT has_sequence_privilege('marketdata_reader', %s, 'USAGE') OR has_sequence_privilege('marketdata_reader', %s, 'SELECT')", (sequence, sequence))
            assert cur.fetchone()[0] is False


def test_live_retains_repeated_unchanged_observations(accounting_pg) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        pool_id = _insert_pool(cur, "repeated-futures")
        epoch_id = _insert_epoch(cur, pool_id)
        first = _insert_snapshot(cur, pool_id, epoch_id)
        second = _insert_snapshot(
            cur, pool_id, epoch_id, fetched_at="2026-10-22 19:12:06+00"
        )
        assert first != second


def test_live_pool_identity_is_immutable_but_health_is_mutable(accounting_pg) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        pool_id = _insert_pool(cur, "identity-futures")
        try:
            cur.execute("SET ROLE accounting_coordinator")
            cur.execute(
                "UPDATE accounting_pools SET eligibility_state='ELIGIBLE', "
                "updated_at=clock_timestamp() WHERE id=%s",
                (pool_id,),
            )
            with pytest.raises(Exception):
                cur.execute(
                    "UPDATE accounting_pools SET pool_key='rewritten' WHERE id=%s",
                    (pool_id,),
                )
        finally:
            cur.execute("RESET ROLE")
        cur.execute("SELECT pool_key, eligibility_state FROM accounting_pools WHERE id=%s", (pool_id,))
        assert cur.fetchone() == ("identity-futures", "ELIGIBLE")


def test_live_approved_epoch_bootstrap_is_only_coordinator_epoch_write(accounting_pg) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        approved_pool = _insert_pool(cur, "approved-bootstrap")
        invalid_pool = _insert_pool(cur, "invalid-bootstrap", "SPOT")
        hostile_pool = _insert_pool(cur, "hostile-bootstrap")
        hostile_epoch = _insert_epoch(cur, hostile_pool)
        try:
            cur.execute("SET ROLE accounting_coordinator")
            cur.execute(
                "SELECT public.initialize_accounting_risk_timezone('UTC')"
            )
            with pytest.raises(Exception):
                cur.execute(
                    "INSERT INTO accounting_epochs "
                    "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,actor,reason) "
                    "VALUES (%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY',"
                    "'2026-10-22 19:11:53+00','direct','direct')",
                    (approved_pool,),
                )
            with pytest.raises(Exception):
                cur.execute(
                    "UPDATE accounting_epochs SET state='ACTIVE' WHERE id=%s",
                    (hostile_epoch,),
                )
            cur.execute(
                "SELECT id::text, cutoff_at, state FROM "
                "public.ensure_approved_accounting_epoch(%s)",
                (approved_pool,),
            )
            first = cur.fetchone()
            cur.execute(
                "SELECT id::text, cutoff_at, state FROM "
                "public.ensure_approved_accounting_epoch(%s)",
                (approved_pool,),
            )
            assert cur.fetchone() == first
            assert first[1].isoformat() == "2026-10-22T19:11:53+00:00"
            assert first[2] == "RECONSTRUCTING"
            with pytest.raises(Exception, match="approved Binance Futures USDT pool"):
                cur.execute(
                    "SELECT * FROM public.ensure_approved_accounting_epoch(%s)",
                    (invalid_pool,),
                )
            with pytest.raises(Exception, match="does not match approved reconstruction"):
                cur.execute(
                    "SELECT * FROM public.ensure_approved_accounting_epoch(%s)",
                    (hostile_pool,),
                )
        finally:
            cur.execute("RESET ROLE")
        cur.execute(
            "SELECT actor, reason, reconstruction_method, is_reconstructed, "
            "baseline_wallet, tie_out_evidence FROM accounting_epochs WHERE id=%s",
            (first[0],),
        )
        assert cur.fetchone() == (
            "accounting-coordinator",
            "approved current-era reconstruction",
            "VENUE_INCOME_REPLAY",
            True,
            None,
            None,
        )


def test_live_catalog_constraints_privileges_and_safe_downgrade(accounting_pg) -> None:
    name, conn = accounting_pg
    with conn.cursor() as cur:
        cur.execute("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename = ANY(%s)", (list(TABLES),))
        assert {row[0] for row in cur.fetchall()} == TABLES
        for table in TABLES:
            cur.execute("SELECT has_table_privilege('strategy_user', %s, 'SELECT') OR has_table_privilege('strategy_user', %s, 'INSERT') OR has_table_privilege('strategy_user', %s, 'UPDATE') OR has_table_privilege('strategy_user', %s, 'DELETE')", (table, table, table, table))
            assert cur.fetchone()[0] is False
            cur.execute("SELECT EXISTS (SELECT 1 FROM pg_catalog.pg_class c CROSS JOIN LATERAL pg_catalog.aclexplode(COALESCE(c.relacl, pg_catalog.acldefault('r', c.relowner))) a WHERE c.oid=%s::regclass AND a.grantee=0 AND a.privilege_type IN ('SELECT','INSERT','UPDATE','DELETE'))", (table,))
            assert cur.fetchone()[0] is False
            for role in ("accounting_manager", "relay_rw"):
                cur.execute("SELECT has_table_privilege(%s, %s, 'SELECT')", (role, table))
                assert cur.fetchone()[0] is (role == "relay_rw")
                cur.execute("SELECT has_table_privilege(%s, %s, 'INSERT') OR has_table_privilege(%s, %s, 'UPDATE') OR has_table_privilege(%s, %s, 'DELETE')", (role, table, role, table, role, table))
                assert cur.fetchone()[0] is False
            cur.execute("SELECT has_table_privilege('accounting_coordinator', %s, 'DELETE')", (table,))
            assert cur.fetchone()[0] is False
        cur.execute("SELECT has_table_privilege('accounting_coordinator', 'accounting_epochs', 'INSERT') OR has_table_privilege('accounting_coordinator', 'accounting_epochs', 'UPDATE')")
        assert cur.fetchone()[0] is False
        cur.execute("SELECT has_function_privilege('accounting_coordinator', 'public.ensure_approved_accounting_epoch(uuid)', 'EXECUTE')")
        assert cur.fetchone()[0] is True
        cur.execute("SELECT has_function_privilege('public', 'public.ensure_approved_accounting_epoch(uuid)', 'EXECUTE')")
        assert cur.fetchone()[0] is False
        for sequence in ("venue_account_snapshots_id_seq", "venue_account_events_id_seq"):
            cur.execute("SELECT has_sequence_privilege('strategy_user', %s, 'USAGE')", (sequence,))
            assert cur.fetchone()[0] is False
            cur.execute("SELECT has_sequence_privilege('accounting_coordinator', %s, 'USAGE')", (sequence,))
            assert cur.fetchone()[0] is True
            cur.execute("SELECT EXISTS (SELECT 1 FROM pg_catalog.pg_class c CROSS JOIN LATERAL pg_catalog.aclexplode(COALESCE(c.relacl, pg_catalog.acldefault('S', c.relowner))) a WHERE c.oid=%s::regclass AND a.grantee=0)", (sequence,))
            assert cur.fetchone()[0] is False

        cur.execute("INSERT INTO accounting_pools (pool_key, venue, account_fingerprint, pool_kind, asset, account_mode, eligibility_state) VALUES ('futures-a','BINANCE','acct-a','FUTURES','USDT','SINGLE_ASSET','RECONSTRUCTING'), ('spot-a','BINANCE','acct-a','SPOT','USDT','SPOT','RECONSTRUCTING') RETURNING id")
        futures_id, spot_id = [row[0] for row in cur.fetchall()]
        assert futures_id != spot_id
        cur.execute(
            "SELECT public.initialize_accounting_risk_timezone('UTC')"
        )
        cur.execute("INSERT INTO accounting_epochs (pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,risk_timezone,actor,reason) VALUES (%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY','2026-10-22 19:11:53+00','UTC','schema-test','approved cutoff') RETURNING id", (futures_id,))
        epoch_id = cur.fetchone()[0]
        with pytest.raises(Exception):
            cur.execute("INSERT INTO accounting_epochs (pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,risk_timezone,actor,reason) VALUES (%s,'ACTIVE',FALSE,'SIGNED_BASELINE','2026-10-23 00:00:00+00','UTC','schema-test','collision')", (futures_id,))
        cur.execute("INSERT INTO venue_account_snapshots (pool_id,epoch_id,source_endpoint,source_event_time,fetched_at,coordinator_revision,raw_payload_hash,account_mode,position_mode,freshness_state,asset,wallet_balance,total_margin_balance,total_unrealized_profit,available_balance,raw_payload) VALUES (%s,%s,'/fapi/v2/account','2026-10-22 19:12:00+00','2026-10-22 19:12:01+00','test-rev','snapshot-hash','SINGLE_ASSET','HEDGE','RECONSTRUCTING','USDT',%s,%s,%s,%s,'{}') RETURNING id", (futures_id, epoch_id, Decimal('123.123456789012345678'), Decimal('125.000000000000000001'), Decimal('-0.000000000000000001'), Decimal('100.123456789012345678')))
        snapshot_id = cur.fetchone()[0]
        cur.execute("UPDATE accounting_epochs SET baseline_wallet=%s, baseline_snapshot_id=%s, baseline_source_hash='snapshot-hash' WHERE id=%s", (Decimal('123.123456789012345678'), snapshot_id, epoch_id))
        with pytest.raises(Exception):
            cur.execute("UPDATE accounting_epochs SET baseline_wallet=999 WHERE id=%s", (epoch_id,))
        cur.execute("SELECT baseline_wallet::text FROM accounting_epochs WHERE id=%s", (epoch_id,))
        assert cur.fetchone()[0] == '123.123456789012345678'
        with pytest.raises(Exception):
            cur.execute("UPDATE venue_account_snapshots SET raw_payload_hash='changed' WHERE id=%s", (snapshot_id,))

        event_values = ("/fapi/v1/income", "COMMISSION", "USDT", "BTCUSDT", "tx-1", "acct-a:COMMISSION:tx-1", "2026-10-22 19:12:02+00", "2026-10-22 19:12:03+00", Decimal('-0.123456789012345678'), "event-hash", "{}")
        cur.execute("INSERT INTO venue_account_events (pool_id,epoch_id,source_endpoint,event_type,asset,symbol,venue_transaction_id,venue_identity,event_time,fetched_at,amount,raw_payload_hash,raw_payload) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", (futures_id, epoch_id, *event_values))
        with pytest.raises(Exception):
            cur.execute("INSERT INTO venue_account_events (pool_id,epoch_id,source_endpoint,event_type,asset,symbol,venue_transaction_id,venue_identity,event_time,fetched_at,amount,raw_payload_hash,raw_payload) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", (futures_id, epoch_id, *event_values))
        cur.execute("INSERT INTO venue_account_events (pool_id,source_endpoint,event_type,asset,symbol,venue_transaction_id,venue_identity,event_time,fetched_at,amount,raw_payload_hash,raw_payload) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", (spot_id, *event_values))

    refused = _manager_alembic(name, "downgrade 010_drop_order_attempts_cluster")
    assert refused.returncode != 0
    assert "refusing downgrade 012: accounting pool identity exists" in refused.stdout + refused.stderr
    with conn.cursor() as cur:
        cur.execute("SELECT version_num FROM alembic_version")
        assert cur.fetchone()[0] == "019_accounting_source_settlement"
        cur.execute("TRUNCATE venue_account_events, venue_account_snapshots, accounting_ingestion_watermarks, accounting_epochs, accounting_pools CASCADE")
    downgraded = _manager_alembic(name, "downgrade 010_drop_order_attempts_cluster")
    assert downgraded.returncode == 0, downgraded.stdout + downgraded.stderr
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename = ANY(%s)", (list(TABLES),))
        assert cur.fetchone()[0] == 0


def test_live_exact_fill_read_is_scoped_to_accounting_coordinator(accounting_pg) -> None:
    _, conn = accounting_pg
    with conn.cursor() as cur:
        for role, expected in (
            ("accounting_coordinator", True),
            ("accounting_reader", False),
            ("accounting_manager", False),
            ("relay_rw", False),
        ):
            cur.execute(
                "SELECT has_table_privilege(%s, 'public.order_events', 'SELECT')",
                (role,),
            )
            assert cur.fetchone()[0] is expected
        for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
            cur.execute(
                "SELECT has_table_privilege("
                "'accounting_coordinator', 'public.order_events', %s)",
                (privilege,),
            )
            assert cur.fetchone()[0] is False
