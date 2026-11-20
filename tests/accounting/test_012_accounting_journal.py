"""Contracts for Alembic 012's append-only accounting journal schema."""
from __future__ import annotations

from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
from threading import Event
import time
import uuid
from zoneinfo import ZoneInfo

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
MIGRATION = ROOT / "alembic/versions/012_accounting_journal.py"
GRANTS = ROOT / "scripts/role-separation-grants.sql"
TABLES = {
    "accounting_journal_events",
    "accounting_postings",
    "account_reconciliation_runs",
    "accounting_daily_baselines",
}


def _migration() -> str:
    return MIGRATION.read_text(encoding="utf-8")


def _phase3_reset_allocation(strategy_id: str) -> tuple[list[dict[str, str]], str]:
    allocations = [{"strategy_id": strategy_id, "allocation_pct": "0"}]
    canonical = {"allocation_version": 1, "allocations": allocations}
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    return allocations, hashlib.sha256(encoded).hexdigest()


def _fixed_reset_allocation(
    strategy_id: str, amount: str = "0.000",
) -> tuple[list[dict[str, str]], str]:
    targets = [{"strategy_id": strategy_id, "target_realized_wallet": amount}]
    canonical = {"capital_version": 1, "targets": targets}
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    return targets, hashlib.sha256(encoded).hexdigest()


def _capital_policy_metadata(
    cursor, strategy_id: str, pool_key: str, *, safety_buffer_pct: str = "0.00",
    updated_at_sql: str = "clock_timestamp()",
) -> str:
    """Publish the exact existing Strategies runtime policy metadata atomically."""
    policy = {
        "allocation_pct": None,
        "compounding": "realized_only",
        "compounding_enabled": False,
        "pool": pool_key,
        "safety_buffer_pct": safety_buffer_pct,
        "sizing_basis": "realized_wallet",
        "slicing": {"fraction": None, "mode": "equal_max_open_trade_fraction"},
    }
    policy_hash = hashlib.sha256(
        json.dumps(policy, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    values = (
        ("config_capital_pool", pool_key),
        ("config_capital_allocation_pct", ""),
        ("config_capital_compounding", "realized_only"),
        ("config_capital_compounding_enabled", "false"),
        ("config_capital_safety_buffer_pct", safety_buffer_pct),
        ("config_capital_sizing_basis", "realized_wallet"),
        ("config_capital_slicing_mode", "equal_max_open_trade_fraction"),
        ("config_capital_slicing_fraction", ""),
        ("config_capital_policy_hash", policy_hash),
    )
    cursor.execute(
        "WITH authority_time AS (SELECT " + updated_at_sql + " AS updated_at) "
        "INSERT INTO metadata(strategy_id,key,value,updated_at) "
        "SELECT %s,v.key,v.value,authority_time.updated_at FROM (VALUES "
        + ",".join(["(%s,%s)"] * len(values))
        + ") AS v(key,value) CROSS JOIN authority_time "
        "ON CONFLICT(strategy_id,key) DO UPDATE SET value=EXCLUDED.value,"
        "updated_at=EXCLUDED.updated_at",
        (strategy_id, *(item for pair in values for item in pair)),
    )
    return policy_hash


def _compact(text: str) -> str:
    return re.sub(r"\s+", " ", text).lower()


def test_revision_012_creates_only_phase2_journal_tables() -> None:
    sql = _migration()
    assert 'revision = "012_accounting_journal"' in sql
    assert 'down_revision = "011_accounting_observation"' in sql
    assert set(re.findall(r'op\.create_table\(\s*"([^"]+)"', sql)) == TABLES


def test_schema_encodes_precision_domains_cash_types_and_preview_lifecycle() -> None:
    compact = _compact(_migration())
    assert "numeric(38, 18)" in compact
    assert "fk_accounting_postings_event_domain" in compact
    assert "currency" in compact and "asset" in compact and "pool_id" in compact
    for status in ("reconstructing", "healthy", "stale", "broken", "blocked_external"):
        assert status in compact
    for cash_type in ("deposit", "withdrawal", "pool_transfer"):
        assert cash_type in compact
    for field in (
        "operation_kind", "preview_payload_hash", "preview_source_hash",
        "operator_identity", "preview_token_hash", "lifecycle_state",
        "expires_at", "consumed_at",
    ):
        assert field in compact
    assert "reset_preview" in compact
    assert "accounting_cash_movements" not in compact
    assert "strategy_capital_allocations" not in compact
    assert "capital_reservations" not in compact


def test_append_only_balance_compensation_and_idempotency_are_database_enforced() -> None:
    compact = _compact(_migration())
    assert "reject_accounting_evidence_mutation" in compact
    assert "accounting evidence is append-only" in compact
    assert "check_accounting_event_conservation" in compact
    assert "accounting event postings do not conserve the event amount" in compact
    assert "compensates_event_id" in compact
    assert "correction must exactly reverse its compensated event" in compact
    assert "uq_accounting_journal_source_event" in compact
    assert "append_accounting_journal_event" in compact
    assert "idempotent journal replay conflicts with immutable event" in compact
    assert "trunc((posting->>'amount')::numeric, 3)" in compact
    assert "house/rounding" in compact


def test_security_definer_functions_and_explicit_revokes_are_least_privilege() -> None:
    compact = _compact(_migration())
    assert "create role accounting_reset_intent nologin noinherit nosuperuser" in compact
    for function in (
        "append_accounting_journal_event",
        "record_account_reconciliation_run",
        "create_accounting_reset_preview",
        "consume_accounting_reset_preview",
                "finish_accounting_reset_preview",
                "read_accounting_manager_account_model",
                "read_accounting_manager_health",
                "record_accounting_daily_baseline",
        "set_accounting_metadata",
        "initialize_accounting_risk_timezone",
    ):
        assert re.search(
            rf"create or replace function public\.{function}\(.*?"
            r"security definer set search_path = pg_catalog, public, pg_temp",
            compact,
        )
        assert f"revoke all on function public.{function}" in compact
    for table in TABLES:
        assert f'"{table}"' in compact
    assert "revoke all on table public.{table}" in compact
    assert "from public, strategy_user, marketdata_reader, accounting_manager" in compact
    assert "grant execute on function public.append_accounting_journal_event" in compact
    assert "to accounting_ingest" in compact
    assert "grant execute on function public.create_accounting_reset_preview" in compact
    assert "to accounting_reset_intent" in compact
    assert "grant accounting_reset_intent to accounting_manager" in compact
    assert "protect_accounting_metadata" in compact
    assert "strategy_id = '__system__'" in compact
    assert "like 'accounting.%'" in compact


def test_uid_identity_upgrade_repairs_manager_membership_and_protects_legacy_rebind() -> None:
    compact = _compact(_migration())
    upgrade = compact.split("def upgrade()", 1)[1].split("def downgrade()", 1)[0]
    downgrade = compact.split("def downgrade()", 1)[1]
    assert "revoke accounting_reader from accounting_manager" in upgrade
    assert "revoke accounting_reader from accounting_manager" in downgrade
    assert re.search(
        r"create or replace function public\.rebind_empty_accounting_pool_identity\(.*?"
        r"security definer set search_path = pg_catalog, public, pg_temp",
        upgrade,
    )
    for evidence in (
        "accounting_epochs", "venue_account_snapshots", "venue_account_events",
        "accounting_ingestion_watermarks", "accounting_journal_events",
        "account_reconciliation_runs", "accounting_daily_baselines",
    ):
        assert evidence in upgrade
    assert "operator migration required" in upgrade
    assert "grant execute on function public.rebind_empty_accounting_pool_identity" in upgrade
    assert "to accounting_ingest" in upgrade


def test_v1_uid_rebind_retires_unbound_reconstruction_only() -> None:
    upgrade = _compact(_migration())
    function = re.search(
        r"create or replace function public\.rebind_unbound_accounting_pool_identity\(.*?"
        r"\$function\$;",
        upgrade,
        re.DOTALL,
    )
    assert function is not None
    body = function.group(0)
    assert "nt-v3:binance-account:v1:binance:" in body
    assert "baseline_snapshot_id is not null" in body
    assert "entry_authorization_enabled" in body
    assert "state = 'closed'" in body
    assert "'reconstructing', true" in body
    assert "explicit environment-bound reset required" in body
    assert "security definer" in body
    assert "set search_path = pg_catalog, public, pg_temp" in body


def test_spot_reconstruction_bootstrap_is_fixed_null_and_coordinator_only() -> None:
    compact = _compact(_migration())
    assert "ensure_approved_spot_accounting_epoch" in compact
    assert "pool.pool_kind = 'spot'" in compact
    assert "upper(pool.account_mode) = 'cash'" in compact
    assert "'venue_trade_replay'" in compact
    assert "approved spot current-era reconstruction" in compact
    assert "approved_epoch.baseline_wallet is not null" in compact
    assert "revoke all on function public.ensure_approved_spot_accounting_epoch(uuid) from public" in compact
    assert "grant execute on function public.ensure_approved_spot_accounting_epoch(uuid) to accounting_coordinator" in compact
    assert "drop function public.ensure_approved_spot_accounting_epoch(uuid)" in compact


def test_task22_bootstrap_contract_defers_baseline_and_activation_to_task23() -> None:
    compact = _compact(_migration())
    bootstrap = compact[
        compact.index("create or replace function public.ensure_approved_spot_accounting_epoch"):
        compact.index("create or replace function public.append_accounting_journal_event")
    ]
    assert "'reconstructing'" in bootstrap
    assert "approved_epoch.baseline_wallet is not null" in bootstrap
    assert "approved_epoch.baseline_snapshot_id is not null" in bootstrap
    assert "approved_epoch.baseline_source_hash is not null" in bootstrap
    assert "approved_epoch.tie_out_evidence is not null" in bootstrap
    assert "approved_epoch.activated_at is not null" in bootstrap
    assert "update public.accounting_epochs" not in bootstrap


def test_role_separation_workflow_carries_phase2_membership_and_named_reads() -> None:
    compact = _compact(GRANTS.read_text(encoding="utf-8"))
    assert "accounting_reset_intent" in compact
    assert "grant accounting_reset_intent to accounting_manager" in compact
    relay_grants = " ".join(
        statement for statement in compact.split(";") if "to relay_rw" in statement
    )
    for table in TABLES:
        assert table not in relay_grants


def test_downgrade_refuses_financial_evidence_and_is_empty_fixture_only() -> None:
    compact = _compact(_migration())
    assert "refusing downgrade 012: accounting journal evidence exists" in compact
    assert "refusing downgrade 012: accounting pool identity exists" in compact
    for table in TABLES:
        assert f"exists (select 1 from public.{table} limit 1)" in compact
    assert "exists (select 1 from public.accounting_pools limit 1)" in compact
    assert "strategy_id = '__system__' and key like 'accounting.%'" in compact
    assert "populated accounting downgrade is unsupported" in compact
    assert "preserve the schema and use forward operational rollback" in compact


def _mapped_port(name: str) -> str:
    return _docker(
        "inspect", "-f",
        '{{(index (index .NetworkSettings.Ports "5432/tcp") 0).HostPort}}', name,
    ).stdout.strip()


def _manager_alembic(name: str, revision: str, *, risk_timezone: str | None = None):
    dsn = "postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:5432/nt_trading"
    command = [
        "run", "--rm", "--network", f"container:{name}",
        "-e", f"TRADING_OPS_DSN={dsn}",
        "-e", "TRADING_OPS_DSN_FILE=", "-e", "POSTGRES_DSN_FILE=",
    ]
    if risk_timezone is not None:
        command.extend(("-e", f"RISK_TIMEZONE={risk_timezone}"))
    command.extend((
        "-v", f"{ROOT / 'alembic'}:/app/alembic:ro",
        "-v", f"{ROOT / 'nui/sdk'}:/app/sdk:ro",
        "--entrypoint", "sh", MANAGER_IMAGE,
        "-c", f"alembic -c /app/alembic/alembic.ini {revision}",
    ))
    return _docker(*command, timeout=120)


@contextmanager
def _database_at_accounting_observation(label: str):
    _require_docker_and_image()
    _require_manager_image()
    psycopg2 = pytest.importorskip("psycopg2")
    name = f"nt-accounting-012-upgrade-{label}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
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
            if (
                _docker("exec", name, "pg_isready", "-U", "nt_trading_ops", "-d", "nt_trading").returncode == 0
                and _INIT_DONE_MARKER in _logs(name)
            ):
                outcome = "init_ok"
                break
            time.sleep(2)
        assert outcome == "init_ok", "\n".join(_logs(name).splitlines()[-30:])
        upgraded = _manager_alembic(name, "upgrade 011_accounting_observation")
        assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr
        port = _mapped_port(name)
        connection = psycopg2.connect(
            f"postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:{port}/nt_trading",
            connect_timeout=10,
        )
        connection.autocommit = True
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE OR REPLACE FUNCTION public.ensure_approved_accounting_epoch(
                    p_pool_id uuid
                ) RETURNS TABLE(id uuid, cutoff_at timestamptz, state text)
                LANGUAGE plpgsql
                SECURITY DEFINER
                SET search_path = pg_catalog, public
                AS $function$
                DECLARE
                    approved_epoch public.accounting_epochs%ROWTYPE;
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1 FROM public.accounting_pools AS pool
                         WHERE pool.id = p_pool_id
                           AND pool.venue = 'BINANCE'
                           AND pool.pool_kind = 'FUTURES'
                           AND pool.asset = 'USDT'
                           AND pg_catalog.upper(pool.account_mode) = 'SINGLE_ASSET'
                    ) THEN
                        RAISE EXCEPTION 'approved Binance Futures USDT pool is required'
                            USING ERRCODE = '55000';
                    END IF;
                    INSERT INTO public.accounting_epochs AS epoch
                        (pool_id, state, is_reconstructed, reconstruction_method,
                         cutoff_at, actor, reason)
                    VALUES
                        (p_pool_id, 'RECONSTRUCTING', TRUE, 'VENUE_INCOME_REPLAY',
                         '2026-10-22 19:11:53+00'::timestamptz,
                         'accounting-coordinator',
                         'approved current-era reconstruction')
                    ON CONFLICT (pool_id) WHERE epoch.state <> 'CLOSED' DO NOTHING
                    RETURNING epoch.* INTO approved_epoch;
                    IF NOT FOUND THEN
                        SELECT epoch.* INTO approved_epoch
                          FROM public.accounting_epochs AS epoch
                         WHERE epoch.pool_id = p_pool_id AND epoch.state <> 'CLOSED';
                    END IF;
                    RETURN QUERY SELECT approved_epoch.id, approved_epoch.cutoff_at,
                                        approved_epoch.state;
                END
                $function$
            """)
            cursor.execute(
                "ALTER FUNCTION public.ensure_approved_accounting_epoch(uuid) "
                "OWNER TO accounting_owner"
            )
            cursor.execute(
                "GRANT EXECUTE ON FUNCTION "
                "public.ensure_approved_accounting_epoch(uuid) "
                "TO accounting_coordinator"
            )
            cursor.execute(
                "INSERT INTO accounting_pools "
                "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,"
                "eligibility_state) VALUES "
                "(%s,'BINANCE',%s,'FUTURES','USDT','SINGLE_ASSET','RECONSTRUCTING') "
                "RETURNING id",
                (f"upgrade-{label}", f"account-{label}"),
            )
            pool_id = cursor.fetchone()[0]
            cursor.execute(
                "INSERT INTO accounting_epochs "
                "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,"
                "actor,reason) VALUES "
                "(%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY',"
                "'2026-10-22 19:11:53+00','schema-test','legacy epoch') RETURNING id",
                (pool_id,),
            )
            epoch_id = cursor.fetchone()[0]
        yield name, connection, epoch_id
        connection.close()
    finally:
        _docker("rm", "-f", "-v", name)


@pytest.mark.parametrize("risk_timezone", ("Asia/Dubai", "UTC"))
def test_live_012_upgrade_binds_legacy_epoch_from_confirmed_environment(
    risk_timezone: str,
) -> None:
    with _database_at_accounting_observation(risk_timezone.replace("/", "-")) as (
        name, connection, epoch_id,
    ):
        upgraded = _manager_alembic(
            name, "upgrade 012_accounting_journal", risk_timezone=risk_timezone,
        )
        assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT risk_timezone FROM accounting_epochs WHERE id=%s",
                (epoch_id,),
            )
            assert cursor.fetchone() == (risk_timezone,)
            cursor.execute(
                "SELECT value FROM metadata WHERE strategy_id='__system__' "
                "AND key='accounting.risk_timezone'"
            )
            assert cursor.fetchone() == (risk_timezone,)
            cursor.execute(
                "SELECT source,actor,result,detail FROM nui_audit_log "
                "WHERE action='accounting_risk_timezone_migrated'"
            )
            assert cursor.fetchone() == (
                "accounting_migration", "alembic-012", "succeeded", risk_timezone,
            )
            cursor.execute(
                "INSERT INTO accounting_pools "
                "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,"
                "eligibility_state) VALUES "
                "(%s,'BINANCE',%s,'FUTURES','USDT','SINGLE_ASSET','RECONSTRUCTING') "
                "RETURNING id",
                (f"post-upgrade-{risk_timezone}", f"post-upgrade-{risk_timezone}"),
            )
            post_upgrade_pool = cursor.fetchone()[0]
            cursor.execute("SET ROLE accounting_coordinator")
            cursor.execute(
                "SELECT id FROM public.ensure_approved_accounting_epoch(%s)",
                (post_upgrade_pool,),
            )
            post_upgrade_epoch = cursor.fetchone()[0]
            cursor.execute("RESET ROLE")
            cursor.execute(
                "SELECT risk_timezone FROM accounting_epochs WHERE id=%s",
                (post_upgrade_epoch,),
            )
            assert cursor.fetchone() == (risk_timezone,)


def test_live_012_upgrade_refuses_missing_or_invalid_environment_atomically() -> None:
    with _database_at_accounting_observation("missing-calendar") as (
        name, connection, epoch_id,
    ):
        missing = _manager_alembic(name, "upgrade 012_accounting_journal")
        assert missing.returncode != 0
        assert "Set RISK_TIMEZONE to an exact IANA ZoneInfo key" in (
            missing.stdout + missing.stderr
        )
        invalid = _manager_alembic(
            name, "upgrade 012_accounting_journal", risk_timezone="UTC+04:00",
        )
        assert invalid.returncode != 0
        assert "Set RISK_TIMEZONE to an exact IANA ZoneInfo key" in (
            invalid.stdout + invalid.stderr
        )
        with connection.cursor() as cursor:
            cursor.execute("SELECT version_num FROM alembic_version")
            assert cursor.fetchone() == ("011_accounting_observation",)
            cursor.execute(
                "SELECT risk_timezone FROM accounting_epochs WHERE id=%s",
                (epoch_id,),
            )
            assert cursor.fetchone() == (None,)
            cursor.execute(
                "SELECT count(*) FROM metadata WHERE strategy_id='__system__' "
                "AND key='accounting.risk_timezone'"
            )
            assert cursor.fetchone() == (0,)


def test_live_012_upgrade_preserves_protected_metadata_over_environment_mismatch() -> None:
    with _database_at_accounting_observation("metadata-authority") as (
        name, connection, epoch_id,
    ):
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO metadata(strategy_id,key,value,updated_at) VALUES "
                "('__system__','accounting.risk_timezone','Asia/Dubai',"
                "clock_timestamp())"
            )
        upgraded = _manager_alembic(
            name, "upgrade 012_accounting_journal", risk_timezone="UTC",
        )
        assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT risk_timezone FROM accounting_epochs WHERE id=%s",
                (epoch_id,),
            )
            assert cursor.fetchone() == ("Asia/Dubai",)
            cursor.execute(
                "SELECT value FROM metadata WHERE strategy_id='__system__' "
                "AND key='accounting.risk_timezone'"
            )
            assert cursor.fetchone() == ("Asia/Dubai",)
            cursor.execute(
                "SELECT count(*) FROM nui_audit_log "
                "WHERE action='accounting_risk_timezone_migrated'"
            )
            assert cursor.fetchone() == (0,)


@pytest.fixture
def accounting_journal_pg():
    _require_docker_and_image()
    _require_manager_image()
    psycopg2 = pytest.importorskip("psycopg2")
    name = f"nt-accounting-012-{os.getpid()}-{uuid.uuid4().hex[:8]}"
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
            if (
                _docker("exec", name, "pg_isready", "-U", "nt_trading_ops", "-d", "nt_trading").returncode == 0
                and _INIT_DONE_MARKER in _logs(name)
            ):
                outcome = "init_ok"
                break
            time.sleep(2)
        assert outcome == "init_ok", "\n".join(_logs(name).splitlines()[-30:])
        upgraded = _manager_alembic(name, "upgrade head")
        assert upgraded.returncode == 0, upgraded.stdout + upgraded.stderr
        copied = _docker("cp", str(GRANTS), f"{name}:/tmp/role-separation-grants.sql")
        assert copied.returncode == 0, copied.stderr
        applied = _docker(
            "exec", name, "psql", "-v", "ON_ERROR_STOP=1", "-U", "nt_trading_ops",
            "-d", "nt_trading", "-f", "/tmp/role-separation-grants.sql",
        )
        assert applied.returncode == 0, applied.stdout + applied.stderr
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


def _pool_epoch(cur, key: str, kind: str = "FUTURES"):
    cur.execute(
        "SELECT public.initialize_accounting_risk_timezone('Asia/Dubai')"
    )
    mode = "SINGLE_ASSET" if kind == "FUTURES" else "CASH"
    cur.execute(
        "INSERT INTO accounting_pools "
        "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,eligibility_state) "
        "VALUES (%s,'BINANCE',%s,%s,'USDT',%s,'RECONSTRUCTING') RETURNING id",
        (key, f"acct-{key}", kind, mode),
    )
    pool_id = cur.fetchone()[0]
    cur.execute(
        "INSERT INTO accounting_epochs "
        "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,"
        "risk_timezone,actor,reason) "
        "VALUES (%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY',"
        "'2026-10-22 19:11:53+00','Asia/Dubai',"
        "'schema-test','approved cutoff') RETURNING id",
        (pool_id,),
    )
    return pool_id, cur.fetchone()[0]


def _snapshot(
    cur,
    pool_id,
    epoch_id,
    identity: str,
    *,
    freshness: str = "FRESH",
    asset: str = "USDT",
    wallet: str | None = "10",
    spot_free: str | None = None,
    spot_locked: str | None = None,
    fetched_at: str = "2026-10-28 00:00:01+00",
    raw_payload: dict | None = None,
):
    cur.execute(
        "INSERT INTO venue_account_snapshots "
        "(pool_id,epoch_id,source_endpoint,source_event_time,fetched_at,"
        "coordinator_revision,raw_payload_hash,account_mode,position_mode,"
        "freshness_state,asset,wallet_balance,total_margin_balance,"
        "total_unrealized_profit,available_balance,spot_free,spot_locked,raw_payload) "
        "VALUES (%s,%s,'schema-test',%s,%s,"
        "'schema-test',%s,'SINGLE_ASSET','HEDGE',%s,%s,%s,%s,0,%s,%s,%s,%s::jsonb) "
        "RETURNING id",
        (
            pool_id, epoch_id, fetched_at, fetched_at, f"snapshot-{identity}", freshness, asset,
            None if wallet is None else Decimal(wallet),
            None if wallet is None else Decimal(wallet),
            None if wallet is None else Decimal(wallet),
            None if spot_free is None else Decimal(spot_free),
            None if spot_locked is None else Decimal(spot_locked),
            json.dumps(raw_payload or {}),
        ),
    )
    return cur.fetchone()[0]


def _reconcile(
    cur,
    epoch_id,
    snapshot_id,
    *,
    expected: str = "10",
    observed: str = "10",
    source_fresh_at: str = "2026-10-28 00:00:01+00",
    asset: str = "USDT",
    entry_authorization: bool = True,
    status: str = "HEALTHY",
):
    cur.execute(
        "SELECT current_role,session_user,p.id,p.pool_kind,p.asset,e.cutoff_at,"
        "e.baseline_wallet FROM accounting_epochs e "
        "JOIN accounting_pools p ON p.id=e.pool_id WHERE e.id=%s",
        (epoch_id,),
    )
    prior_role, session_user, pool_id, pool_kind, pool_asset, cutoff_at, baseline = (
        cur.fetchone()
    )
    cur.execute(
        "SELECT wallet_balance,raw_payload_hash,fetched_at,asset "
        "FROM venue_account_snapshots WHERE id=%s AND pool_id=%s AND epoch_id=%s",
        (snapshot_id, pool_id, epoch_id),
    )
    snapshot = cur.fetchone()
    if pool_kind == "SPOT":
        cur.execute(
            "SELECT public.record_spot_account_reconciliation_run("
            "%s,'USDT',%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                epoch_id, asset, snapshot_id, Decimal(expected), Decimal(observed),
                source_fresh_at,
                snapshot[1] if snapshot is not None else "missing-snapshot",
                status, entry_authorization,
            ),
        )
        return cur.fetchone()[0]

    if (
        baseline is None
        and snapshot is not None
        and asset == pool_asset
        and snapshot[3] == pool_asset
    ):
        assert prior_role in {session_user, "accounting_coordinator"}
        cur.execute("RESET ROLE")
        try:
            cur.execute(
                "SELECT COALESCE(sum(amount) FILTER(WHERE event_type<>"
                "'OPENING_ALLOCATION' AND currency='USDT' AND asset='USDT'),0) "
                "FROM accounting_journal_events WHERE epoch_id=%s",
                (epoch_id,),
            )
            movement = Decimal(cur.fetchone()[0])
            cur.execute(
                "UPDATE accounting_epochs SET baseline_wallet=%s,"
                "baseline_snapshot_id=%s,baseline_source_hash=%s WHERE id=%s",
                (Decimal(expected) - movement, snapshot_id, snapshot[1], epoch_id),
            )
        finally:
            if prior_role != session_user:
                cur.execute("SET ROLE accounting_coordinator")
    cursor_time = snapshot[2] if snapshot is not None else source_fresh_at
    cur.execute(
        "WITH watermark AS MATERIALIZED ("
        " SELECT * FROM public.advance_accounting_ingestion_watermark("
        "  %s,%s,'binance_fapi_v1_income',%s,%s,'journal-test')"
        ") SELECT result.reconciliation_run_id FROM watermark "
        "CROSS JOIN LATERAL "
        "public.record_futures_account_reconciliation_with_settlement("
        "%s,'USDT',%s,%s,%s,%s,%s,%s) AS result",
        (
            pool_id, epoch_id, cursor_time, cutoff_at,
            epoch_id, asset, snapshot_id, Decimal(expected), source_fresh_at,
            cursor_time, entry_authorization,
        ),
    )
    return cur.fetchone()[0]


def _venue_event(cur, pool_id, epoch_id, identity: str, event_type: str, amount: str, asset: str = "USDT"):
    cur.execute(
        "INSERT INTO venue_account_events "
        "(pool_id,epoch_id,source_endpoint,event_type,asset,venue_identity,event_time,"
        "fetched_at,amount,raw_payload_hash,raw_payload) VALUES "
        "(%s,%s,'schema-test',%s,%s,%s,'2026-10-28 00:00:00+00',"
        "clock_timestamp(),%s,%s,'{}') "
        "RETURNING id",
        (pool_id, epoch_id, event_type, asset, identity, Decimal(amount), f"hash-{identity}"),
    )
    return cur.fetchone()[0]


def _append(cur, epoch_id, source_event_id, event_type: str, amount: str, postings, *, key: str, compensates=None, currency="USDT", asset="USDT", event_time="2026-10-28 00:00:00+00"):
    cur.execute(
        "SELECT public.append_accounting_journal_event("
        "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)",
        (
            epoch_id, source_event_id, event_type, currency, asset, Decimal(amount),
            key, compensates, event_time, json.dumps(postings),
        ),
    )
    return cur.fetchone()[0]


def _posting(scope: str, key: str, component: str, amount: str, currency="USDT", asset="USDT"):
    return {
        "account_scope": scope,
        "account_key": key,
        "component": component,
        "amount": amount,
        "currency": currency,
        "asset": asset,
    }


def test_live_uid_rebind_is_limited_to_empty_reconstructing_legacy_pool(
    accounting_journal_pg,
) -> None:
    _, conn = accounting_journal_pg
    legacy = hashlib.sha256(b"legacy-account").hexdigest()
    evidence_legacy = hashlib.sha256(b"legacy-evidence").hexdigest()
    uid_fingerprint = hashlib.sha256(
        b"nt-v3:binance-account:v1:BINANCE:123456789"
    ).hexdigest()
    other_uid_fingerprint = hashlib.sha256(
        b"nt-v3:binance-account:v1:BINANCE:987654321"
    ).hexdigest()
    with conn.cursor() as cur:
        cur.execute("BEGIN")
        cur.execute(
            "INSERT INTO accounting_pools "
            "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,"
            "eligibility_state) VALUES "
            "('empty-legacy','BINANCE',%s,'FUTURES','USDT','SINGLE_ASSET',"
            "'RECONSTRUCTING') RETURNING id",
            (legacy,),
        )
        empty_pool_id = cur.fetchone()[0]
        cur.execute("SET ROLE accounting_coordinator")
        cur.execute(
            "SELECT public.rebind_empty_accounting_pool_identity(%s,%s,%s)",
            ("empty-legacy", "legacy-account", uid_fingerprint),
        )
        assert cur.fetchone() == (True,)
        cur.execute(
            "SELECT account_fingerprint FROM accounting_pools WHERE id=%s",
            (empty_pool_id,),
        )
        assert cur.fetchone() == (uid_fingerprint,)
        cur.execute("SAVEPOINT immutable_identity")
        with pytest.raises(Exception, match="permission denied|accounting pool identity is immutable"):
            cur.execute(
                "UPDATE accounting_pools SET account_fingerprint=%s WHERE id=%s",
                (other_uid_fingerprint, empty_pool_id),
            )
        cur.execute("ROLLBACK TO SAVEPOINT immutable_identity")
        cur.execute("RESET ROLE")

        cur.execute(
            "INSERT INTO accounting_pools "
            "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,"
            "eligibility_state) VALUES "
            "('legacy-with-evidence','BINANCE',%s,'FUTURES','USDT','SINGLE_ASSET',"
            "'RECONSTRUCTING') RETURNING id",
            (evidence_legacy,),
        )
        evidence_pool_id = cur.fetchone()[0]
        cur.execute(
            "SELECT public.initialize_accounting_risk_timezone('UTC')"
        )
        cur.execute(
                "INSERT INTO accounting_epochs "
                "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,"
                "risk_timezone,actor,reason) "
                "VALUES (%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY',"
                "'2026-10-22 19:11:53+00','UTC','schema-test','evidence guard')",
            (evidence_pool_id,),
        )
        cur.execute("SET ROLE accounting_coordinator")
        cur.execute("SAVEPOINT evidence_guard")
        with pytest.raises(Exception, match="operator migration required"):
            cur.execute(
                "SELECT public.rebind_empty_accounting_pool_identity(%s,%s,%s)",
                ("legacy-with-evidence", "legacy-evidence", uid_fingerprint),
            )
        cur.execute("ROLLBACK TO SAVEPOINT evidence_guard")
        cur.execute(
            "SELECT account_fingerprint FROM accounting_pools WHERE id=%s",
            (evidence_pool_id,),
        )
        assert cur.fetchone() == (evidence_legacy,)
        cur.execute("ROLLBACK")


def test_live_v1_uid_rebind_retires_raw_reconstruction_without_mixing(
    accounting_journal_pg,
) -> None:
    from tests.accounting import test_observation_coordinator as coordinator_tests

    _, conn = accounting_journal_pg
    account_uid = 123456789
    legacy_v1 = hashlib.sha256(
        f"nt-v3:binance-account:v1:BINANCE:{account_uid}".encode()
    ).hexdigest()
    environment_v2 = hashlib.sha256(
        f"nt-v3:venue-account:v2:BINANCE:demo:{account_uid}".encode()
    ).hexdigest()
    with conn.cursor() as cur:
        cur.execute("BEGIN")
        cur.execute(
            "INSERT INTO accounting_pools "
            "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,"
            "position_mode,eligibility_state) VALUES "
            "('v1-raw-reconstruction','BINANCE',%s,'FUTURES','USDT',"
            "'SINGLE_ASSET','HEDGE','RECONSTRUCTING') RETURNING id",
            (legacy_v1,),
        )
        pool_id = cur.fetchone()[0]
        cur.execute(
            "SELECT public.initialize_accounting_risk_timezone('UTC')"
        )
        cur.execute(
                "INSERT INTO accounting_epochs "
                "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,"
                "risk_timezone,actor,reason) "
                "VALUES (%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY',"
                "'2026-10-22 19:11:53+00','UTC','accounting-coordinator',"
            "'approved current-era reconstruction') RETURNING id",
            (pool_id,),
        )
        old_epoch = cur.fetchone()[0]
        snapshot_id = _snapshot(
            cur, pool_id, old_epoch, "v1-raw-snapshot", wallet="10",
        )
        event_id = _venue_event(
            cur, pool_id, old_epoch, "v1-raw-income", "DEPOSIT", "1",
        )
        cur.execute(
            "INSERT INTO accounting_ingestion_watermarks "
            "(pool_id,epoch_id,source_endpoint,cursor_event_time,overlap_boundary,"
            "last_successful_fetch,coordinator_revision) VALUES "
            "(%s,%s,'binance_fapi_v1_income','2026-10-28 00:00:00+00',"
            "'2026-10-27 23:59:00+00',clock_timestamp(),'v1-unbound')",
            (pool_id, old_epoch),
        )

        cur.execute("SET ROLE accounting_coordinator")
        cur.execute(
            "SELECT public.initialize_accounting_risk_timezone('UTC')"
        )
        cur.execute(
            "SELECT public.rebind_unbound_accounting_pool_identity(%s,%s,%s)",
            ("v1-raw-reconstruction", account_uid, environment_v2),
        )
        assert cur.fetchone() == (True,)
        cur.execute("RESET ROLE")

        cur.execute(
            "SELECT account_fingerprint,eligibility_state,ineligibility_reason "
            "FROM accounting_pools WHERE id=%s",
            (pool_id,),
        )
        assert cur.fetchone() == (
            environment_v2,
            "RECONSTRUCTING",
            "environment identity upgraded; explicit environment-bound reset required",
        )
        cur.execute(
            "SELECT id,state,cutoff_at,reason FROM accounting_epochs "
            "WHERE pool_id=%s ORDER BY created_at,id",
            (pool_id,),
        )
        epochs = cur.fetchall()
        assert epochs[0][0:2] == (old_epoch, "CLOSED")
        assert epochs[1][1] == "RECONSTRUCTING"
        assert epochs[1][2] > epochs[0][2]
        assert epochs[1][3] == (
            "environment identity upgraded; explicit environment-bound reset required"
        )
        rebound_epoch = coordinator_tests.repository.AccountingRepository(
            conn, revision="environment-v2", account_fingerprint=environment_v2,
        ).reconstructing_epoch(str(pool_id), pool_kind="FUTURES")
        assert rebound_epoch is not None
        assert rebound_epoch.id == str(epochs[1][0])
        assert rebound_epoch.baseline_wallet is None
        cur.execute(
            "SELECT (SELECT epoch_id FROM venue_account_snapshots WHERE id=%s),"
            "(SELECT epoch_id FROM venue_account_events WHERE id=%s),"
            "(SELECT count(*) FROM accounting_ingestion_watermarks WHERE pool_id=%s)",
            (snapshot_id, event_id, pool_id),
        )
        assert cur.fetchone() == (old_epoch, old_epoch, 0)
        cur.execute("ROLLBACK")


def test_live_v1_uid_rebind_rejects_active_baseline_authority(
    accounting_journal_pg,
) -> None:
    _, conn = accounting_journal_pg
    account_uid = 987654321
    legacy_v1 = hashlib.sha256(
        f"nt-v3:binance-account:v1:BINANCE:{account_uid}".encode()
    ).hexdigest()
    environment_v2 = hashlib.sha256(
        f"nt-v3:venue-account:v2:BINANCE:demo:{account_uid}".encode()
    ).hexdigest()
    with conn.cursor() as cur:
        cur.execute("BEGIN")
        cur.execute(
            "INSERT INTO accounting_pools "
            "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,"
            "position_mode,eligibility_state) VALUES "
            "('v1-active-authority','BINANCE',%s,'FUTURES','USDT',"
            "'SINGLE_ASSET','HEDGE','ELIGIBLE') RETURNING id",
            (legacy_v1,),
        )
        pool_id = cur.fetchone()[0]
        cur.execute(
            "SELECT public.initialize_accounting_risk_timezone('UTC')"
        )
        cur.execute(
                "INSERT INTO accounting_epochs "
                "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,"
                "risk_timezone,actor,reason) "
                "VALUES (%s,'RECONSTRUCTING',FALSE,'EXPLICIT_BINANCE_RESET',"
                "'2026-10-28 00:00:00+00','UTC','operator','signed reset') RETURNING id",
            (pool_id,),
        )
        epoch_id = cur.fetchone()[0]
        snapshot_id = _snapshot(
            cur, pool_id, epoch_id, "v1-active-baseline", wallet="10",
        )
        cur.execute(
            "UPDATE accounting_epochs SET state='ACTIVE',baseline_wallet=10,"
            "baseline_snapshot_id=%s,baseline_source_hash='snapshot-v1-active-baseline',"
            "tie_out_evidence='{}'::jsonb,activated_at=clock_timestamp() WHERE id=%s",
            (snapshot_id, epoch_id),
        )
        cur.execute("SET ROLE accounting_coordinator")
        cur.execute("SAVEPOINT active_authority")
        with pytest.raises(Exception, match="operator reset/migration required"):
            cur.execute(
                "SELECT public.rebind_unbound_accounting_pool_identity(%s,%s,%s)",
                ("v1-active-authority", account_uid, environment_v2),
            )
        cur.execute("ROLLBACK TO SAVEPOINT active_authority")
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT account_fingerprint FROM accounting_pools WHERE id=%s",
            (pool_id,),
        )
        assert cur.fetchone() == (legacy_v1,)
        cur.execute(
            "SELECT state,baseline_snapshot_id FROM accounting_epochs WHERE id=%s",
            (epoch_id,),
        )
        assert cur.fetchone() == ("ACTIVE", snapshot_id)
        cur.execute("ROLLBACK")


def test_live_downgrade_refuses_fresh_environment_bound_pool_and_is_atomic(
    accounting_journal_pg,
) -> None:
    name, conn = accounting_journal_pg
    account_uid = 51515151
    environment_v2 = hashlib.sha256(
        f"nt-v3:venue-account:v2:BINANCE:demo:{account_uid}".encode()
    ).hexdigest()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO accounting_pools "
            "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,"
            "position_mode,eligibility_state) VALUES "
            "('fresh-env-v2-downgrade-guard','BINANCE',%s,'FUTURES','USDT',"
            "'SINGLE_ASSET','HEDGE','RECONSTRUCTING') RETURNING id",
            (environment_v2,),
        )
        pool_id = cur.fetchone()[0]
        cur.execute(
            "SELECT public.initialize_accounting_risk_timezone('UTC')"
        )
        cur.execute(
                "INSERT INTO accounting_epochs "
                "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,"
                "risk_timezone,actor,reason) "
                "VALUES (%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY',"
                "'2026-10-22 19:11:53+00','UTC','accounting-coordinator',"
            "'approved current-era reconstruction') RETURNING id",
            (pool_id,),
        )
        epoch_id = cur.fetchone()[0]
        snapshot_id = _snapshot(
            cur, pool_id, epoch_id, "fresh-env-v2-before-journal",
        )
        cur.execute(
            "SELECT state,cutoff_at,closed_at,reason FROM accounting_epochs WHERE id=%s",
            (epoch_id,),
        )
        epoch_before = cur.fetchone()

    refused = _manager_alembic(name, "downgrade 011_accounting_observation")
    assert refused.returncode != 0
    assert "accounting pool identity exists" in refused.stdout + refused.stderr

    with conn.cursor() as cur:
        cur.execute("SELECT version_num FROM alembic_version")
        assert cur.fetchone() == ("019_accounting_source_settlement",)
        cur.execute(
            "SELECT account_fingerprint FROM accounting_pools WHERE id=%s",
            (pool_id,),
        )
        assert cur.fetchone() == (environment_v2,)
        cur.execute(
            "SELECT state,cutoff_at,closed_at,reason FROM accounting_epochs WHERE id=%s",
            (epoch_id,),
        )
        assert cur.fetchone() == epoch_before
        cur.execute(
            "SELECT raw_payload_hash FROM venue_account_snapshots WHERE id=%s",
            (snapshot_id,),
        )
        assert cur.fetchone() == ("snapshot-fresh-env-v2-before-journal",)


def test_live_downgrade_refuses_environment_bound_rebind_and_is_atomic(
    accounting_journal_pg,
) -> None:
    name, conn = accounting_journal_pg
    account_uid = 42424242
    legacy_v1 = hashlib.sha256(
        f"nt-v3:binance-account:v1:BINANCE:{account_uid}".encode()
    ).hexdigest()
    environment_v2 = hashlib.sha256(
        f"nt-v3:venue-account:v2:BINANCE:demo:{account_uid}".encode()
    ).hexdigest()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO accounting_pools "
            "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,"
            "position_mode,eligibility_state) VALUES "
            "('v1-downgrade-guard','BINANCE',%s,'FUTURES','USDT',"
            "'SINGLE_ASSET','HEDGE','RECONSTRUCTING') RETURNING id",
            (legacy_v1,),
        )
        pool_id = cur.fetchone()[0]
        cur.execute(
            "SELECT public.initialize_accounting_risk_timezone('UTC')"
        )
        cur.execute(
            "INSERT INTO accounting_epochs "
            "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,"
            "risk_timezone,actor,reason) "
            "VALUES (%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY',"
            "'2026-10-22 19:11:53+00','UTC','accounting-coordinator',"
            "'approved current-era reconstruction')",
            (pool_id,),
        )
        cur.execute("SET ROLE accounting_coordinator")
        cur.execute(
            "SELECT public.initialize_accounting_risk_timezone('UTC')"
        )
        cur.execute(
            "SELECT public.rebind_unbound_accounting_pool_identity(%s,%s,%s)",
            ("v1-downgrade-guard", account_uid, environment_v2),
        )
        assert cur.fetchone() == (True,)
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT id,state,cutoff_at,closed_at,reason FROM accounting_epochs "
            "WHERE pool_id=%s ORDER BY created_at,id",
            (pool_id,),
        )
        epochs_before = cur.fetchall()

    refused = _manager_alembic(name, "downgrade 011_accounting_observation")
    assert refused.returncode != 0
    assert "accounting pool identity exists" in refused.stdout + refused.stderr

    with conn.cursor() as cur:
        cur.execute("SELECT version_num FROM alembic_version")
        assert cur.fetchone() == ("019_accounting_source_settlement",)
        cur.execute(
            "SELECT account_fingerprint FROM accounting_pools WHERE id=%s",
            (pool_id,),
        )
        assert cur.fetchone() == (environment_v2,)
        cur.execute(
            "SELECT id,state,cutoff_at,closed_at,reason FROM accounting_epochs "
            "WHERE pool_id=%s ORDER BY created_at,id",
            (pool_id,),
        )
        assert cur.fetchall() == epochs_before
        cur.execute(
            "SELECT pg_catalog.to_regprocedure("
            "'public.rebind_unbound_accounting_pool_identity(text,bigint,text)') "
            "IS NOT NULL"
        )
        assert cur.fetchone() == (True,)


def test_live_hostile_default_acls_are_scrubbed_and_membership_fails_closed() -> None:
    _require_docker_and_image()
    _require_manager_image()
    name = f"nt-accounting-012-hostile-{os.getpid()}-{uuid.uuid4().hex[:8]}"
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
            if (
                _docker("exec", name, "pg_isready", "-U", "nt_trading_ops", "-d", "nt_trading").returncode == 0
                and _INIT_DONE_MARKER in _logs(name)
            ):
                outcome = "init_ok"
                break
            time.sleep(2)
        assert outcome == "init_ok", "\n".join(_logs(name).splitlines()[-30:])
        upgraded_011 = _manager_alembic(name, "upgrade 011_accounting_observation")
        assert upgraded_011.returncode == 0, upgraded_011.stdout + upgraded_011.stderr
        hostile = _docker(
            "exec", name, "psql", "-v", "ON_ERROR_STOP=1", "-U", "nt_trading_ops",
            "-d", "nt_trading", "-c",
            "CREATE ROLE hostile_accounting_acl NOLOGIN; "
            "GRANT accounting_ingest TO hostile_accounting_acl; "
            "ALTER DEFAULT PRIVILEGES FOR ROLE nt_trading_ops "
            "GRANT INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON TABLES "
            "TO hostile_accounting_acl; "
            "ALTER DEFAULT PRIVILEGES FOR ROLE nt_trading_ops "
            "GRANT EXECUTE ON FUNCTIONS TO hostile_accounting_acl;",
        )
        assert hostile.returncode == 0, hostile.stdout + hostile.stderr

        refused = _manager_alembic(name, "upgrade 012_accounting_journal")
        assert refused.returncode != 0
        assert "unexpected accounting role membership" in refused.stdout + refused.stderr
        removed_membership = _docker(
            "exec", name, "psql", "-v", "ON_ERROR_STOP=1", "-U", "nt_trading_ops",
            "-d", "nt_trading", "-c",
            "REVOKE accounting_ingest FROM hostile_accounting_acl;",
        )
        assert removed_membership.returncode == 0, removed_membership.stderr
        upgraded_012 = _manager_alembic(name, "upgrade 012_accounting_journal")
        assert upgraded_012.returncode == 0, upgraded_012.stdout + upgraded_012.stderr

        catalog = _docker(
            "exec", name, "psql", "-U", "nt_trading_ops", "-d", "nt_trading",
            "-At", "-c",
            "SELECT count(*) FROM pg_catalog.pg_class c "
            "CROSS JOIN LATERAL pg_catalog.aclexplode(COALESCE(c.relacl, "
            "pg_catalog.acldefault(CASE WHEN c.relkind='S' THEN 'S'::\"char\" "
            "ELSE 'r'::\"char\" END, c.relowner))) acl "
            "WHERE c.relname IN ('accounting_journal_events','accounting_postings',"
            "'account_reconciliation_runs','accounting_daily_baselines') "
            "AND acl.grantee='hostile_accounting_acl'::regrole; "
            "SELECT count(*) FROM pg_catalog.pg_proc p "
            "CROSS JOIN LATERAL pg_catalog.aclexplode(COALESCE(p.proacl, "
            "pg_catalog.acldefault('f', p.proowner))) acl "
            "WHERE p.proname=ANY(ARRAY["
            "'reject_accounting_evidence_mutation','validate_accounting_journal_event',"
            "'check_accounting_event_conservation','protect_account_reconciliation_run',"
            "'validate_account_reconciliation_run','protect_accounting_metadata',"
            "'append_accounting_journal_event','record_account_reconciliation_run',"
            "'create_accounting_reset_preview','consume_accounting_reset_preview',"
            "'finish_accounting_reset_preview','record_accounting_daily_baseline',"
            "'set_accounting_metadata','read_accounting_spot_universe_coverage',"
            "'rebind_empty_accounting_pool_identity',"
            "'rebind_unbound_accounting_pool_identity']) "
            "AND acl.grantee='hostile_accounting_acl'::regrole; "
            "SELECT pg_has_role('hostile_accounting_acl','accounting_ingest','MEMBER'); "
            "SELECT bool_or(has_table_privilege('hostile_accounting_acl',"
            "'public.'||table_name,'INSERT')) FROM (VALUES "
            "('accounting_journal_events'),('accounting_postings'),"
            "('account_reconciliation_runs'),('accounting_daily_baselines')) tables(table_name); "
            "SELECT has_function_privilege('hostile_accounting_acl',"
            "'public.append_accounting_journal_event(uuid,bigint,text,text,text,numeric,"
            "text,uuid,timestamp with time zone,jsonb)','EXECUTE'); "
            "SELECT has_function_privilege('hostile_accounting_acl',"
            "'public.rebind_empty_accounting_pool_identity(text,text,text)',"
            "'EXECUTE');",
        )
        assert catalog.returncode == 0, catalog.stderr
        assert catalog.stdout.strip().splitlines() == ["0", "0", "f", "f", "f", "f"]
    finally:
        _docker("rm", "-f", "-v", name)


def test_live_compensation_is_unique_and_exact_posting_inverse(accounting_journal_pg) -> None:
    _, conn = accounting_journal_pg
    with conn.cursor() as cur:
        pool_id, epoch_id = _pool_epoch(cur, "compensation-futures")
        source_id = _venue_event(cur, pool_id, epoch_id, "deposit-comp", "DEPOSIT", "5.125")
        cur.execute("SET ROLE accounting_coordinator")
        original = _append(
            cur, epoch_id, source_id, "DEPOSIT", "5.125",
            [_posting("HOUSE", "HOUSE/RESERVE", "DEPOSIT", "5.125")],
            key="venue:deposit-comp",
        )
        with pytest.raises(Exception, match="exact inverse"):
            _append(
                cur, epoch_id, None, "CORRECTION", "-5.125",
                [_posting("HOUSE", "HOUSE/RECONCILIATION", "CORRECTION", "-5.125")],
                key="bad-coordinate-correction", compensates=original,
            )
        correction = _append(
            cur, epoch_id, None, "CORRECTION", "-5.125",
            [_posting("HOUSE", "HOUSE/RESERVE", "DEPOSIT", "-5.125")],
            key="exact-correction", compensates=original,
        )
        assert correction != original
        with pytest.raises(Exception, match="uq_accounting_journal_one_compensation"):
            _append(
                cur, epoch_id, None, "CORRECTION", "-5.125",
                [_posting("HOUSE", "HOUSE/RESERVE", "DEPOSIT", "-5.125")],
                key="second-correction", compensates=original,
            )
        opening = _append(
            cur, epoch_id, None, "OPENING_ALLOCATION", "100",
            [_posting(
                "HOUSE", "HOUSE/UNATTRIBUTED", "OPENING_ALLOCATION", "100",
            )],
            key="reset-opening",
        )
        with pytest.raises(Exception, match="opening allocation"):
            _append(
                cur, epoch_id, None, "CORRECTION", "-100",
                [_posting(
                    "HOUSE", "HOUSE/UNATTRIBUTED", "OPENING_ALLOCATION", "-100",
                )],
                key="opening-correction", compensates=opening,
            )


def test_live_spot_bootstrap_accepts_cash_and_creates_only_null_reconstruction(
    accounting_journal_pg,
) -> None:
    _, conn = accounting_journal_pg
    with conn.cursor() as cur:
        cur.execute("BEGIN")
        pools: dict[str, object] = {}
        for key, venue, kind, asset in (
            ("bootstrap-cash", "BINANCE", "SPOT", "USDT"),
            ("bootstrap-wrong-venue", "OTHER", "SPOT", "USDT"),
            ("bootstrap-wrong-kind", "BINANCE", "FUTURES", "USDT"),
            ("bootstrap-wrong-asset", "BINANCE", "SPOT", "USDC"),
        ):
            cur.execute(
                "INSERT INTO accounting_pools "
                "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,"
                "eligibility_state) VALUES (%s,%s,%s,%s,%s,'CASH','RECONSTRUCTING') "
                "RETURNING id",
                (key, venue, f"acct-{key}", kind, asset),
            )
            pools[key] = cur.fetchone()[0]

        cur.execute("SET ROLE accounting_coordinator")
        cur.execute(
            "SELECT public.initialize_accounting_risk_timezone('UTC')"
        )
        cur.execute(
            "SELECT id,state FROM public.ensure_approved_spot_accounting_epoch(%s)",
            (pools["bootstrap-cash"],),
        )
        epoch_id, state = cur.fetchone()
        assert state == "RECONSTRUCTING"
        cur.execute(
            "SELECT is_reconstructed,reconstruction_method,baseline_wallet,"
            "baseline_snapshot_id,baseline_source_hash,tie_out_evidence,activated_at "
            "FROM accounting_epochs WHERE id=%s",
            (epoch_id,),
        )
        assert cur.fetchone() == (
            True, "VENUE_TRADE_REPLAY", None, None, None, None, None,
        )
        cur.execute(
            "SELECT has_table_privilege(current_user,'public.accounting_epochs','INSERT'),"
            "has_table_privilege(current_user,'public.accounting_epochs','UPDATE')"
        )
        assert cur.fetchone() == (False, False)

        for key in (
            "bootstrap-wrong-venue", "bootstrap-wrong-kind", "bootstrap-wrong-asset",
        ):
            cur.execute("SAVEPOINT rejected_pool")
            with pytest.raises(Exception, match="approved Binance Spot USDT pool is required"):
                cur.execute(
                    "SELECT * FROM public.ensure_approved_spot_accounting_epoch(%s)",
                    (pools[key],),
                )
            cur.execute("ROLLBACK TO SAVEPOINT rejected_pool")
            cur.execute("RELEASE SAVEPOINT rejected_pool")

        cur.execute(
            "SELECT count(*) FROM accounting_epochs WHERE pool_id = ANY(%s::uuid[])",
            (list(pools.values()),),
        )
        assert cur.fetchone()[0] == 1
        cur.execute("ROLLBACK")


def test_live_reset_preview_state_machine_binds_single_use_cas(accounting_journal_pg) -> None:
    _, conn = accounting_journal_pg
    allocations, allocation_hash = _phase3_reset_allocation("PREVIEW-COMPAT")
    reset_audit = {
        "allocation_version": 1,
        "allocation_config_hash": allocation_hash,
        "allocations": allocations,
    }
    with conn.cursor() as cur:
        pool_id, _ = _pool_epoch(cur, "preview-futures")
        cur.execute("SET ROLE accounting_manager")
        cur.execute(
            "SELECT public.create_accounting_reset_preview("
            "%s,'payload-hash','source-hash','operator-a','token-hash',"
            "clock_timestamp()+interval '5 minutes',%s::jsonb)",
            (pool_id, json.dumps(reset_audit)),
        )
        preview_id = cur.fetchone()[0]
        for operator, token in (("operator-b", "token-hash"), ("operator-a", "wrong-token")):
            cur.execute(
                "SELECT public.consume_accounting_reset_preview("
                "%s,'payload-hash','source-hash',%s,%s,'{}'::jsonb)",
                (preview_id, operator, token),
            )
            assert cur.fetchone()[0] is False
        cur.execute(
            "SELECT public.consume_accounting_reset_preview("
            "%s,'payload-hash','source-hash','operator-a','token-hash','{}'::jsonb)",
            (preview_id,),
        )
        assert cur.fetchone()[0] is True
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT lifecycle_state, consumed_at IS NOT NULL "
            "FROM account_reconciliation_runs WHERE id=%s",
            (preview_id,),
        )
        assert cur.fetchone() == ("EXECUTING", True)
        cur.execute("SET ROLE accounting_manager")
        cur.execute(
            "SELECT public.consume_accounting_reset_preview("
            "%s,'payload-hash','source-hash','operator-a','token-hash','{}'::jsonb)",
            (preview_id,),
        )
        assert cur.fetchone()[0] is False
        cur.execute(
            "SELECT public.finish_accounting_reset_preview("
            "%s,'operator-a','token-hash','FAILED','test failure','{}'::jsonb)",
            (preview_id,),
        )
        assert cur.fetchone()[0] is True
        cur.execute(
            "SELECT public.finish_accounting_reset_preview("
            "%s,'operator-a','token-hash','FAILED','again','{}'::jsonb)",
            (preview_id,),
        )
        assert cur.fetchone()[0] is False
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT lifecycle_state, preview_payload_hash, preview_source_hash, "
            "operator_identity, preview_token_hash, expires_at IS NOT NULL "
            "FROM account_reconciliation_runs WHERE id=%s",
            (preview_id,),
        )
        assert cur.fetchone() == (
            "FAILED", "payload-hash", "source-hash", "operator-a", "token-hash", True,
        )


def test_live_reset_activation_is_one_transaction_and_starts_blocked(accounting_journal_pg) -> None:
    from nui.sdk.risk_calendar import journal_baseline_amount, risk_day_window
    from tests.accounting import test_observation_coordinator as coordinator_tests

    _, conn = accounting_journal_pg
    source_hash = "a" * 64
    token_hash = "b" * 64
    payload_hash = "c" * 64
    targets, capital_hash = _fixed_reset_allocation("RESET-COMPAT")
    reset_audit = {
        "risk_timezone": "Asia/Dubai", "capital_version": 1,
        "capital_hash": capital_hash, "targets": targets,
        "reason": "activate fixed futures accounting reset",
    }
    with conn.cursor() as cur:
        pool_id, old_epoch = _pool_epoch(cur, "activation-futures")
        _capital_policy_metadata(
            cur, "RESET-COMPAT", "activation-futures", safety_buffer_pct="7.50",
            updated_at_sql="clock_timestamp()-interval '1 day'",
        )
        source_payload = {
            "credential_fingerprint": "acct-activation-futures",
            "venue": "BINANCE", "account_uid": 111,
            "binance_environment": "demo",
            "account_evidence": {
                "wallet_balance": "321.123456789012345678",
                "raw_payload_hash": "1" * 64,
            },
            "signed_balances": [], "symbol_universe": None,
            "flat": True, "orderless": True,
        }
        activation_sql = (
            "SELECT public.activate_fixed_accounting_reset("
            "%s,'operator-a',%s,%s,%s,clock_timestamp(),clock_timestamp(),"
            "'single_asset','hedge',321.123456789012345678,'USDT',"
            "NULL,NULL,'[]'::jsonb,'[]'::jsonb,'null'::jsonb,"
            "%s::jsonb,%s::jsonb,1,%s,%s::jsonb)"
        )
        activation_params = (
            None, token_hash, source_hash, "acct-activation-futures",
            json.dumps(source_payload), json.dumps(reset_audit), capital_hash,
            json.dumps(targets),
        )
        cur.execute("SET ROLE accounting_manager")
        cur.execute(
            "SELECT public.set_accounting_risk_timezone("
            "'Asia/Dubai','operator-a','{\"risk_timezone\":\"Asia/Dubai\"}'::jsonb)"
        )
        cur.execute(
            "SELECT public.create_fixed_accounting_reset_preview("
            "%s,%s,%s,'operator-a',%s,clock_timestamp()+interval '5 minutes',"
            "%s::jsonb)",
            (pool_id, payload_hash, source_hash, token_hash, json.dumps(reset_audit)),
        )
        preview_id = cur.fetchone()[0]
        cur.execute(
            "SELECT public.consume_accounting_reset_preview("
            "%s,%s,%s,'operator-a',%s,'{}'::jsonb)",
            (preview_id, payload_hash, source_hash, token_hash),
        )
        assert cur.fetchone()[0] is True
        activation_params = (preview_id, *activation_params[1:])
        with pytest.raises(Exception, match="canonical recent strategy capital metadata"):
            cur.execute(activation_sql, activation_params)
        cur.execute("RESET ROLE")
        policy_hash = _capital_policy_metadata(
            cur, "RESET-COMPAT", "activation-futures", safety_buffer_pct="7.50",
        )
        cur.execute(
            "UPDATE metadata SET value=%s WHERE strategy_id='RESET-COMPAT' "
            "AND key='config_capital_policy_hash'", ("f" * 64,),
        )
        cur.execute("SET ROLE accounting_manager")
        with pytest.raises(Exception, match="capital policy metadata hash mismatch"):
            cur.execute(activation_sql, activation_params)
        cur.execute("RESET ROLE")
        policy_hash = _capital_policy_metadata(
            cur, "RESET-COMPAT", "activation-futures", safety_buffer_pct="7.50",
        )
        cur.execute("SET ROLE accounting_manager")
        cur.execute(activation_sql, activation_params)
        result = cur.fetchone()[0]
        assert result["preview_id"] == str(preview_id)
        assert result["state"] == "ACTIVE"
        new_epoch = result["epoch_id"]
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT id::text,state,baseline_wallet::text,baseline_source_hash,"
            "tie_out_evidence->>'difference',activated_at IS NOT NULL,"
            "tie_out_evidence->>'binance_environment' "
            "FROM accounting_epochs WHERE pool_id=%s ORDER BY created_at",
            (pool_id,),
        )
        epochs = cur.fetchall()
        assert epochs[0][0:2] == (str(old_epoch), "CLOSED")
        assert epochs[1] == (
            new_epoch, "ACTIVE", "321.123456789012345678", source_hash, "0", True,
            "demo",
        )
        cur.execute(
            "SELECT account_scope,account_key,sum(amount)::text "
            "FROM accounting_postings WHERE epoch_id=%s "
            "GROUP BY account_scope,account_key ORDER BY account_scope,account_key",
            (new_epoch,),
        )
        assert cur.fetchall() == [
            ("HOUSE", "HOUSE/RESERVE", "321.123456789012345678"),
            ("HOUSE", "HOUSE/UNATTRIBUTED", "0.000000000000000000"),
            ("STRATEGY", "RESET-COMPAT", "0.000000000000000000"),
        ]
        cur.execute(
            "SELECT frozen_safety_buffer_pct,capital_policy_hash,"
            "e.tie_out_evidence->'capital_risk_policy'->>'house_reserve_floor' "
            "FROM strategy_capital_allocations a JOIN accounting_epochs e "
            "ON e.id=a.epoch_id WHERE a.epoch_id=%s AND a.strategy_id='RESET-COMPAT'",
            (new_epoch,),
        )
        assert cur.fetchone() == (
            Decimal("7.50"), policy_hash, "321.123456789012345678",
        )
        cur.execute(
            "SELECT lifecycle_state FROM account_reconciliation_runs WHERE id=%s",
            (preview_id,),
        )
        assert cur.fetchone()[0] == "SUCCEEDED"
        cur.execute(
            "SELECT status,entry_authorization_enabled,difference::text "
            "FROM account_reconciliation_runs WHERE epoch_id=%s",
            (new_epoch,),
        )
        assert cur.fetchone() == ("HEALTHY", False, "0.000000000000000000")
        cur.execute(
            "SELECT action FROM nui_audit_log WHERE action LIKE 'accounting_reset_%' ORDER BY id"
        )
        assert [row[0] for row in cur.fetchall()] == [
            "accounting_reset_previewed", "accounting_reset_attempt",
            "accounting_reset_succeeded",
        ]
        cur.execute("SET ROLE accounting_coordinator")
        repo = coordinator_tests.repository.AccountingRepository(
            conn, revision="reset-reconcile-test",
        )
        journal = repo.load_journal_events(new_epoch)
        immediate = coordinator_tests.main.reconcile_futures(
            baseline_wallet=Decimal("321.123456789012345678"),
            journal_events=journal,
            observed_wallet=Decimal("321.123456789012345678"),
            unrealized_pnl=Decimal("0"),
            observed_margin_balance=Decimal("321.123456789012345678"),
        )
        assert immediate.status == "HEALTHY"
        assert immediate.expected_wallet == Decimal("321.123456789012345678")

        opening_time_ms = next(
            event.event_time_ms for event in journal
            if event.event_type == "OPENING_ALLOCATION"
        )
        pnl_time = datetime.fromtimestamp(
            opening_time_ms / 1000, tz=timezone.utc,
        ) + timedelta(seconds=1)
        _append(
            cur, new_epoch, None, "TRADE_REALIZED_PNL", "5",
            [_posting(
                "HOUSE", "HOUSE/UNATTRIBUTED", "TRADE_REALIZED_PNL", "5",
            )],
            key="after-reset-pnl", event_time=pnl_time.isoformat(),
        )
        journal = repo.load_journal_events(new_epoch)
        local_opening = datetime.fromtimestamp(
            opening_time_ms / 1000, tz=timezone.utc,
        ).astimezone(ZoneInfo("Asia/Dubai"))
        next_day = risk_day_window(
            local_opening.date() + timedelta(days=1), "Asia/Dubai",
        )
        next_day_amount = journal_baseline_amount(
            Decimal("321.123456789012345678"), journal, next_day,
        )
        assert next_day_amount == Decimal("326.123456789012345678")
        cur.execute(
            "SELECT id::text FROM account_reconciliation_runs "
            "WHERE epoch_id=%s AND operation_kind='RECONCILIATION' "
            "ORDER BY created_at DESC LIMIT 1",
            (new_epoch,),
        )
        reconciliation_id = cur.fetchone()[0]
        repo.record_daily_baseline(
            epoch_id=new_epoch, risk_date=next_day.risk_date,
            risk_timezone="Asia/Dubai", currency="USDT", asset="USDT",
            amount=next_day_amount, reconciliation_run_id=reconciliation_id,
        )
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT amount::text,risk_timezone FROM accounting_daily_baselines "
            "WHERE epoch_id=%s AND risk_date=%s",
            (new_epoch, next_day.risk_date),
        )
        assert cur.fetchone() == ("326.123456789012345678", "Asia/Dubai")


def test_live_manager_reads_only_durable_complete_spot_universe_coverage(
    accounting_journal_pg,
) -> None:
    _, conn = accounting_journal_pg
    with conn.cursor() as cur:
        pool_id, epoch_id = _pool_epoch(cur, "spot-coverage", kind="SPOT")
        for symbol, covered_through in (
            ("BTCUSDT", "2026-10-28 00:00:00+00"),
            ("ETHUSDT", "2026-10-28 00:01:00+00"),
        ):
            cur.execute(
                "INSERT INTO accounting_ingestion_watermarks "
                "(pool_id,epoch_id,source_endpoint,cursor_event_time,overlap_boundary,"
                "last_successful_fetch,coordinator_revision) "
                "VALUES (%s,%s,%s,%s,%s,clock_timestamp(),'coverage-test')",
                (
                    pool_id, epoch_id, f"binance_spot:trades:{symbol}", covered_through,
                    "2026-10-27 00:00:00+00",
                ),
            )
        cur.execute("SET ROLE accounting_manager")
        cur.execute(
            "SELECT public.read_accounting_spot_universe_coverage(%s,%s::jsonb)",
            (pool_id, json.dumps(["BTCUSDT", "ETHUSDT"])),
        )
        assert cur.fetchone()[0].isoformat() == "2026-10-28T00:00:00+00:00"
        cur.execute(
            "SELECT public.read_accounting_spot_universe_coverage(%s,%s::jsonb)",
            (pool_id, json.dumps(["BTCUSDT", "NEWUSDT"])),
        )
        assert cur.fetchone()[0] is None
        with pytest.raises(Exception):
            cur.execute(
                "SELECT cursor_event_time FROM accounting_ingestion_watermarks "
                "WHERE pool_id=%s",
                (pool_id,),
            )
        cur.execute("RESET ROLE")


def test_live_spot_reset_loads_immediately_with_exact_quantities_and_unknown_basis(
    accounting_journal_pg,
) -> None:
    from tests.accounting import test_observation_coordinator as coordinator_tests

    _, conn = accounting_journal_pg
    source_hash = "d" * 64
    credential = "acct-activation-spot"
    targets, capital_hash = _fixed_reset_allocation("S11")
    reset_audit = {
        "risk_timezone": "Asia/Dubai", "capital_version": 1,
        "capital_hash": capital_hash, "targets": targets,
        "reason": "activate fixed spot accounting reset",
    }
    signed_balances = [
        {"asset": "USDT", "free": "99.5", "locked": "0.5", "total": "100.0"},
        {"asset": "BTC", "free": "0.01", "locked": "0.002", "total": "0.012"},
        {"asset": "ETH", "free": "0", "locked": "0", "total": "0"},
    ]
    inventory = [{"asset": "BTC", "amount": "0.012"}]
    universe = {
        "complete": True,
        "endpoint": "/api/v3/exchangeInfo",
        "markets": [
            {"symbol": "BTCUSDT", "base_asset": "BTC", "quote_asset": "USDT", "status": "TRADING"},
            {"symbol": "ETHUSDT", "base_asset": "ETH", "quote_asset": "USDT", "status": "TRADING"},
        ],
        "provenance_hash": "e" * 64,
        "coverage_required_through": "2026-10-28T00:00:00+00:00",
    }
    source_payload = {
        "credential_fingerprint": credential,
        "venue": "BINANCE", "account_uid": 222,
        "binance_environment": "demo",
        "account_evidence": {
            "signed_balances": signed_balances,
            "raw_payload_hash": "2" * 64,
        },
        "signed_balances": signed_balances,
        "symbol_universe": universe,
        "flat": True,
        "orderless": True,
    }
    with conn.cursor() as cur:
        pool_id, _ = _pool_epoch(cur, "activation-spot", kind="SPOT")
        _capital_policy_metadata(cur, "S11", "activation-spot")
        cur.execute("SET ROLE accounting_manager")
        cur.execute(
            "SELECT public.set_accounting_risk_timezone("
            "'Asia/Dubai','operator-a','{\"risk_timezone\":\"Asia/Dubai\"}'::jsonb)"
        )
        cur.execute(
            "SELECT public.create_fixed_accounting_reset_preview("
            "%s,'payload-spot',%s,'operator-a','token-spot',"
            "clock_timestamp()+interval '5 minutes',"
            "%s::jsonb)",
            (pool_id, source_hash, json.dumps(reset_audit)),
        )
        preview_id = cur.fetchone()[0]
        cur.execute(
            "SELECT public.consume_accounting_reset_preview("
            "%s,'payload-spot',%s,'operator-a','token-spot','{}'::jsonb)",
            (preview_id, source_hash),
        )
        assert cur.fetchone()[0] is True
        cur.execute(
            "SELECT public.activate_fixed_accounting_reset("
            "%s,'operator-a','token-spot',%s,%s,'2026-10-28T00:00:00+00',clock_timestamp(),"
            "'cash',NULL,100.0,'USDT',99.5,0.5,%s::jsonb,%s::jsonb,%s::jsonb,"
            "%s::jsonb,%s::jsonb,1,%s,%s::jsonb)",
            (
                preview_id, source_hash, credential, json.dumps(inventory),
                json.dumps(signed_balances), json.dumps(universe), json.dumps(source_payload),
                json.dumps(reset_audit), capital_hash, json.dumps(targets),
            ),
        )
        result = cur.fetchone()[0]
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT eligibility_state,ineligibility_reason FROM accounting_pools WHERE id=%s",
            (pool_id,),
        )
        assert cur.fetchone() == ("INELIGIBLE", "Spot opening cost basis unknown")

    repo = coordinator_tests.repository.AccountingRepository(
        conn, revision="test", account_fingerprint=credential,
    )
    loaded = repo.approved_active_epoch(str(pool_id), pool_kind="SPOT")
    assert loaded is not None
    assert loaded.id == result["epoch_id"]
    assert loaded.spot_opening_assets == (("BTC", Decimal("0.012")),)
    assert loaded.spot_opening_costs == ()
    assert loaded.spot_unknown_basis_assets == ("BTC",)
    assert loaded.spot_symbol_registry == (
        ("BTCUSDT", "BTC", "USDT"), ("ETHUSDT", "ETH", "USDT"),
    )
    with pytest.raises(RuntimeError, match="signed Binance account UID"):
        coordinator_tests.repository.AccountingRepository(
            conn, revision="test", account_fingerprint="different-account",
        ).approved_active_epoch(str(pool_id), pool_kind="SPOT")


def test_live_spot_reset_rejects_nonconserving_signed_balance_before_epoch_change(
    accounting_journal_pg,
) -> None:
    _, conn = accounting_journal_pg
    source_hash = "9" * 64
    credential = "acct-invalid-spot"
    targets, capital_hash = _fixed_reset_allocation("S11")
    reset_audit = {
        "risk_timezone": "Asia/Dubai", "capital_version": 1,
        "capital_hash": capital_hash, "targets": targets,
        "reason": "reject invalid fixed spot accounting reset",
    }
    balances = [
        {"asset": "USDT", "free": "100", "locked": "0", "total": "100"},
        {"asset": "BTC", "free": "0.01", "locked": "0.002", "total": "0.013"},
    ]
    universe = {
        "complete": True, "endpoint": "/api/v3/exchangeInfo",
        "markets": [{
            "symbol": "BTCUSDT", "base_asset": "BTC",
            "quote_asset": "USDT", "status": "TRADING",
        }],
        "provenance_hash": "8" * 64,
        "coverage_required_through": "2026-10-28T00:00:00+00:00",
    }
    payload = {
        "credential_fingerprint": credential,
        "venue": "BINANCE", "account_uid": 333,
        "binance_environment": "demo",
        "account_evidence": {
            "signed_balances": balances,
            "raw_payload_hash": "3" * 64,
        },
        "signed_balances": balances, "symbol_universe": universe,
    }
    with conn.cursor() as cur:
        pool_id, old_epoch = _pool_epoch(cur, "invalid-spot", kind="SPOT")
        _capital_policy_metadata(cur, "S11", "invalid-spot")
        cur.execute("SET ROLE accounting_manager")
        cur.execute(
            "SELECT public.set_accounting_risk_timezone("
            "'Asia/Dubai','operator-a','{\"risk_timezone\":\"Asia/Dubai\"}'::jsonb)"
        )
        cur.execute(
            "SELECT public.create_fixed_accounting_reset_preview("
            "%s,'payload-invalid',%s,'operator-a','token-invalid',"
            "clock_timestamp()+interval '5 minutes',"
            "%s::jsonb)",
            (pool_id, source_hash, json.dumps(reset_audit)),
        )
        preview_id = cur.fetchone()[0]
        cur.execute(
            "SELECT public.consume_accounting_reset_preview("
            "%s,'payload-invalid',%s,'operator-a','token-invalid','{}'::jsonb)",
            (preview_id, source_hash),
        )
        assert cur.fetchone()[0] is True
        with pytest.raises(Exception, match="signed balances are invalid"):
            cur.execute(
                "SELECT public.activate_fixed_accounting_reset("
                "%s,'operator-a','token-invalid',%s,%s,"
                "'2026-10-28T00:00:00+00',clock_timestamp(),"
                "'cash',NULL,100,'USDT',100,0,%s::jsonb,%s::jsonb,%s::jsonb,"
                "%s::jsonb,%s::jsonb,1,%s,%s::jsonb)",
                (
                    preview_id, source_hash, credential,
                    json.dumps([{"asset": "BTC", "amount": "0.012"}]),
                    json.dumps(balances), json.dumps(universe), json.dumps(payload),
                    json.dumps(reset_audit), capital_hash, json.dumps(targets),
                ),
            )
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT id,state,reconstruction_method FROM accounting_epochs WHERE pool_id=%s",
            (pool_id,),
        )
        assert cur.fetchall() == [(old_epoch, "RECONSTRUCTING", "VENUE_INCOME_REPLAY")]


def test_live_concurrent_source_replay_is_idempotent_and_event_time_immutable(accounting_journal_pg) -> None:
    name, conn = accounting_journal_pg
    psycopg2 = pytest.importorskip("psycopg2")
    with conn.cursor() as cur:
        pool_id, epoch_id = _pool_epoch(cur, "concurrent-futures")
        source_id = _venue_event(cur, pool_id, epoch_id, "deposit-race", "DEPOSIT", "7.25")
    port = _mapped_port(name)
    dsn = f"postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:{port}/nt_trading"
    postings = [_posting("HOUSE", "HOUSE/RESERVE", "DEPOSIT", "7.25")]

    def deliver() -> str:
        worker = psycopg2.connect(dsn, connect_timeout=10)
        worker.autocommit = True
        try:
            with worker.cursor() as cur:
                cur.execute("SET ROLE accounting_coordinator")
                return str(_append(
                    cur, epoch_id, source_id, "DEPOSIT", "7.25", postings,
                    key="venue:deposit-race",
                ))
        finally:
            worker.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: deliver(), range(2)))
    assert len(set(results)) == 1
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM accounting_journal_events WHERE source_event_id=%s",
            (source_id,),
        )
        assert cur.fetchone()[0] == 1
        cur.execute("SET ROLE accounting_coordinator")
        with pytest.raises(Exception, match="event_time"):
            _append(
                cur, epoch_id, source_id, "DEPOSIT", "7.25", postings,
                key="venue:deposit-race", event_time="2026-10-28 00:00:01+00",
            )


def test_live_entry_authorization_requires_healthy_exact_active_epoch(accounting_journal_pg) -> None:
    _, conn = accounting_journal_pg
    with conn.cursor() as cur:
        pool_id, epoch_id = _pool_epoch(cur, "entry-gate-futures")
        snapshot_id = _snapshot(cur, pool_id, epoch_id, "entry-gate", wallet="10")
        cur.execute("SET ROLE accounting_coordinator")
        reconstructing_run = _reconcile(
            cur, epoch_id, snapshot_id, expected="10", observed="10",
            entry_authorization=True,
        )
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT status,entry_authorization_enabled "
            "FROM account_reconciliation_runs WHERE id=%s",
            (reconstructing_run,),
        )
        assert cur.fetchone() == ("HEALTHY", False)
        cur.execute(
            "UPDATE accounting_epochs SET state='ACTIVE' WHERE id=%s",
            (epoch_id,),
        )
        cur.execute(
            "UPDATE accounting_pools SET eligibility_state='ELIGIBLE' WHERE id=%s",
            (pool_id,),
        )
        cur.execute("SET ROLE accounting_coordinator")
        active_run = _reconcile(
            cur, epoch_id, snapshot_id, expected="10", observed="10",
            entry_authorization=True,
        )
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT status,entry_authorization_enabled "
            "FROM account_reconciliation_runs WHERE id=%s",
            (active_run,),
        )
        assert cur.fetchone() == ("HEALTHY", True)


def test_live_reconciliation_binds_fresh_exact_signed_snapshot_evidence(accounting_journal_pg) -> None:
    _, conn = accounting_journal_pg
    with conn.cursor() as cur:
        pool_id, epoch_id = _pool_epoch(cur, "snapshot-binding-futures")
        cur.execute("UPDATE accounting_epochs SET state='ACTIVE' WHERE id=%s", (epoch_id,))
        valid_zero = _snapshot(cur, pool_id, epoch_id, "valid-zero", wallet="0")
        cur.execute(
            "UPDATE accounting_epochs SET baseline_wallet=0,baseline_snapshot_id=%s,"
            "baseline_source_hash=(SELECT raw_payload_hash "
            "FROM venue_account_snapshots WHERE id=%s) WHERE id=%s",
            (valid_zero, valid_zero, epoch_id),
        )
        stale = _snapshot(
            cur, pool_id, epoch_id, "stale", freshness="STALE", wallet="0",
        )
        wrong_asset = _snapshot(
            cur, pool_id, epoch_id, "wrong-asset", asset="BTC", wallet="0",
        )
        other_pool, other_epoch = _pool_epoch(cur, "snapshot-binding-other")
        cur.execute("UPDATE accounting_epochs SET state='ACTIVE' WHERE id=%s", (other_epoch,))
        wrong_pool = _snapshot(cur, other_pool, other_epoch, "wrong-pool", wallet="0")

        historical_pool, historical_epoch = _pool_epoch(cur, "snapshot-binding-epoch")
        historical_snapshot = _snapshot(
            cur, historical_pool, historical_epoch, "historical", wallet="0",
        )
        cur.execute(
            "UPDATE accounting_epochs SET state='CLOSED' WHERE id=%s",
            (historical_epoch,),
        )
        cur.execute(
            "INSERT INTO accounting_epochs "
            "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,"
            "risk_timezone,actor,reason) "
            "VALUES (%s,'ACTIVE',TRUE,'VENUE_INCOME_REPLAY',"
            "'2026-10-22 19:11:53+00','Asia/Dubai','schema-test',"
            "'replacement epoch') RETURNING id",
            (historical_pool,),
        )
        replacement_epoch = cur.fetchone()[0]

        cur.execute("SET ROLE accounting_coordinator")
        invalid_cases = (
            (epoch_id, None, "0", "2026-10-28 00:00:01+00", "USDT"),
            (epoch_id, wrong_pool, "0", "2026-10-28 00:00:01+00", "USDT"),
            (replacement_epoch, historical_snapshot, "0", "2026-10-28 00:00:01+00", "USDT"),
            (epoch_id, wrong_asset, "0", "2026-10-28 00:00:01+00", "BTC"),
            (epoch_id, valid_zero, "0", "2026-10-28 00:00:02+00", "USDT"),
        )
        for target_epoch, snapshot_id, observed, fresh_at, asset in invalid_cases:
            with pytest.raises(Exception, match="snapshot (?:evidence|assertion)"):
                _reconcile(
                    cur, target_epoch, snapshot_id, expected="0", observed=observed,
                    source_fresh_at=fresh_at, asset=asset,
                )
        cur.execute("RESET ROLE")
        with pytest.raises(Exception, match="snapshot evidence"):
            cur.execute(
                "INSERT INTO account_reconciliation_runs "
                "(pool_id,epoch_id,operation_kind,status,currency,asset,"
                "source_snapshot_id,expected_amount,observed_amount,difference,"
                "source_fresh_at,evidence_watermark,entry_authorization_enabled) "
                "VALUES (%s,%s,'RECONCILIATION','HEALTHY','USDT','USDT',"
                "%s,0,1,1,'2026-10-28 00:00:01+00','wm-direct-bypass',TRUE)",
                (pool_id, epoch_id, valid_zero),
            )
        cur.execute("SET ROLE accounting_coordinator")
        zero_run = _reconcile(cur, epoch_id, valid_zero, expected="0", observed="0")
        stale_run = _reconcile(
            cur, epoch_id, stale, expected="0", observed="0",
            entry_authorization=True,
        )
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT observed_amount, difference FROM account_reconciliation_runs WHERE id=%s",
            (zero_run,),
        )
        assert cur.fetchone() == (Decimal("0"), Decimal("0"))
        cur.execute(
            "SELECT status,entry_authorization_enabled "
            "FROM account_reconciliation_runs WHERE id=%s",
            (stale_run,),
        )
        assert cur.fetchone() == ("BROKEN", False)

        spot_pool, spot_epoch = _pool_epoch(cur, "snapshot-binding-spot", "SPOT")
        cur.execute("UPDATE accounting_epochs SET state='ACTIVE' WHERE id=%s", (spot_epoch,))
        spot_snapshot = _snapshot(
            cur, spot_pool, spot_epoch, "spot", wallet=None,
            spot_free="1.25", spot_locked="0.75",
        )
        cur.execute("SET ROLE accounting_coordinator")
        spot_run = _reconcile(
            cur, spot_epoch, spot_snapshot, expected="2", observed="2",
        )
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT observed_amount FROM account_reconciliation_runs WHERE id=%s",
            (spot_run,),
        )
        assert cur.fetchone()[0] == Decimal("2")


def test_live_entry_authorization_locks_epoch_against_block_or_close_race(
    accounting_journal_pg,
) -> None:
    name, conn = accounting_journal_pg
    psycopg2 = pytest.importorskip("psycopg2")
    port = _mapped_port(name)
    dsn = f"postgresql://nt_trading_ops:accounting-schema-gate@127.0.0.1:{port}/nt_trading"

    for target_state in ("BLOCKED", "CLOSED"):
        with conn.cursor() as cur:
            pool_id, epoch_id = _pool_epoch(
                cur, f"epoch-race-{target_state.lower()}-futures",
            )
            cur.execute("UPDATE accounting_epochs SET state='ACTIVE' WHERE id=%s", (epoch_id,))
            cur.execute(
                "UPDATE accounting_pools SET eligibility_state='ELIGIBLE' WHERE id=%s",
                (pool_id,),
            )
            snapshot_id = _snapshot(
                cur, pool_id, epoch_id, f"race-{target_state.lower()}", wallet="10",
            )
            initial_run = _reconcile(
                cur, epoch_id, snapshot_id, entry_authorization=False,
            )

        blocker = psycopg2.connect(dsn, connect_timeout=10)
        blocker.autocommit = False
        started = Event()
        try:
            with blocker.cursor() as cur:
                cur.execute(
                    "UPDATE accounting_epochs SET state=%s WHERE id=%s",
                    (target_state, epoch_id),
                )

            def authorize() -> tuple[str, bool | str]:
                worker = psycopg2.connect(dsn, connect_timeout=10)
                worker.autocommit = True
                try:
                    with worker.cursor() as cur:
                        cur.execute("SET ROLE accounting_coordinator")
                        started.set()
                        try:
                            run_id = _reconcile(cur, epoch_id, snapshot_id)
                        except Exception as exc:
                            return "ERROR", str(exc)
                        cur.execute("RESET ROLE")
                        cur.execute(
                            "SELECT status,entry_authorization_enabled "
                            "FROM account_reconciliation_runs WHERE id=%s",
                            (run_id,),
                        )
                        status, authorized = cur.fetchone()
                        return status, authorized
                finally:
                    worker.close()

            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(authorize)
                assert started.wait(timeout=5)
                with pytest.raises(FutureTimeoutError):
                    future.result(timeout=0.5)
                blocker.commit()
                result = future.result(timeout=10)
                if target_state == "BLOCKED":
                    assert result == ("HEALTHY", False)
                else:
                    assert result[0] == "ERROR"
                    assert "closed" in result[1]
        finally:
            blocker.close()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM account_reconciliation_runs WHERE epoch_id=%s",
                (epoch_id,),
            )
            assert cur.fetchone()[0] == 1
            cur.execute(
                "SELECT entry_authorization_enabled "
                "FROM account_reconciliation_runs WHERE id=%s",
                (initial_run,),
            )
            assert cur.fetchone() == (False,)


def test_live_spot_non_usdt_snapshot_reconciliation_preserves_asset_domain(
    accounting_journal_pg,
) -> None:
    _, conn = accounting_journal_pg
    with conn.cursor() as cur:
        pool_id, epoch_id = _pool_epoch(cur, "spot-btc-reconciliation", "SPOT")
        cur.execute("UPDATE accounting_epochs SET state='ACTIVE' WHERE id=%s", (epoch_id,))
        snapshot_id = _snapshot(
            cur, pool_id, epoch_id, "spot-btc", asset="BTC", wallet=None,
            spot_free="0.100000000000000001", spot_locked="0.020000000000000002",
        )
        cur.execute("SET ROLE accounting_coordinator")
        run_id = _reconcile(
            cur, epoch_id, snapshot_id,
            expected="0.120000000000000003",
            observed="0.120000000000000003",
            asset="BTC", entry_authorization=False,
        )
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT currency, asset, observed_amount, difference "
            "FROM account_reconciliation_runs WHERE id=%s",
            (run_id,),
        )
        assert cur.fetchone() == (
            "USDT", "BTC", Decimal("0.120000000000000003"), Decimal("0"),
        )


def test_live_stale_snapshot_is_evidence_but_never_healthy_or_authorizing(
    accounting_journal_pg,
) -> None:
    _, conn = accounting_journal_pg
    with conn.cursor() as cur:
        pool_id, epoch_id = _pool_epoch(cur, "stale-reconciliation-futures")
        cur.execute("UPDATE accounting_epochs SET state='ACTIVE' WHERE id=%s", (epoch_id,))
        snapshot_id = _snapshot(
            cur, pool_id, epoch_id, "stale-evidence", freshness="STALE", wallet="10",
        )
        cur.execute("SET ROLE accounting_coordinator")
        run_id = _reconcile(
            cur, epoch_id, snapshot_id, status="HEALTHY",
            entry_authorization=True,
        )
        replayed_run = _reconcile(
            cur, epoch_id, snapshot_id, status="STALE",
            entry_authorization=False,
        )
        assert replayed_run == run_id
        cur.execute("RESET ROLE")
        with pytest.raises(Exception, match="non-FRESH snapshot evidence"):
            cur.execute(
                "INSERT INTO account_reconciliation_runs "
                "(pool_id,epoch_id,operation_kind,status,currency,asset,"
                "source_snapshot_id,expected_amount,observed_amount,difference,"
                "source_fresh_at,evidence_watermark,entry_authorization_enabled) "
                "VALUES (%s,%s,'RECONCILIATION','HEALTHY','USDT','USDT',"
                "%s,10,10,0,'2026-10-28 00:00:01+00','wm-direct-stale',FALSE)",
                (pool_id, epoch_id, snapshot_id),
            )
        cur.execute(
            "SELECT status, entry_authorization_enabled, observed_amount "
            "FROM account_reconciliation_runs WHERE id=%s",
            (run_id,),
        )
        assert cur.fetchone() == ("BROKEN", False, Decimal("10"))


def test_live_all_accounting_money_rejects_nonfinite_and_preserves_zero(
    accounting_journal_pg,
) -> None:
    _, conn = accounting_journal_pg
    with conn.cursor() as cur:
        pool_id, epoch_id = _pool_epoch(cur, "finite-money-futures")
        snapshot_id = _snapshot(cur, pool_id, epoch_id, "finite-zero", wallet="0")
        cur.execute("UPDATE accounting_epochs SET state='ACTIVE' WHERE id=%s", (epoch_id,))
        cur.execute("SET ROLE accounting_coordinator")
        zero_event = _append(
            cur, epoch_id, None, "OPENING_ALLOCATION", "0",
            [_posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "0")],
            key="finite-zero-event",
        )
        for value in ("NaN", "Infinity", "-Infinity"):
            with pytest.raises(Exception):
                _append(
                    cur, epoch_id, None, "OPENING_ALLOCATION", value,
                    [_posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", value)],
                    key=f"nonfinite-event-{value}",
                )
            with pytest.raises(Exception):
                _append(
                    cur, epoch_id, None, "OPENING_ALLOCATION", "0",
                    [_posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", value)],
                    key=f"nonfinite-posting-{value}",
                )
            with pytest.raises(Exception):
                _reconcile(
                    cur, epoch_id, snapshot_id, expected=value, observed="0",
                    entry_authorization=False,
                )
        zero_reconciliation = _reconcile(
            cur, epoch_id, snapshot_id, expected="0", observed="0",
            entry_authorization=False,
        )
        for value in ("NaN", "Infinity", "-Infinity"):
            with pytest.raises(Exception):
                cur.execute(
                    "SELECT public.record_accounting_daily_baseline("
                    "%s,'2026-10-28','Asia/Dubai','USDT','USDT',%s,%s)",
                    (epoch_id, Decimal(value), zero_reconciliation),
                )
        cur.execute(
            "SELECT public.record_accounting_daily_baseline("
            "%s,'2026-10-28','Asia/Dubai','USDT','USDT',0,%s)",
            (epoch_id, zero_reconciliation),
        )
        zero_baseline = cur.fetchone()[0]
        later_reconciliation = _reconcile(
            cur, epoch_id, snapshot_id, expected="0", observed="0",
            entry_authorization=False,
        )
        assert later_reconciliation == zero_reconciliation
        cur.execute(
            "SELECT public.record_accounting_daily_baseline("
            "%s,'2026-10-28','Asia/Dubai','USDT','USDT',0,%s)",
            (epoch_id, later_reconciliation),
        )
        assert cur.fetchone()[0] == zero_baseline
        with pytest.raises(Exception, match="replay conflicts"):
            cur.execute(
                "SELECT public.record_accounting_daily_baseline("
                "%s,'2026-10-28','Asia/Dubai','USDT','USDT',1,%s)",
                (epoch_id, later_reconciliation),
            )
        cur.execute("RESET ROLE")

        nonfinite_snapshot = _snapshot(
            cur, pool_id, epoch_id, "nonfinite-observed", wallet="NaN",
        )
        cur.execute("SET ROLE accounting_coordinator")
        with pytest.raises(Exception):
            _reconcile(
                cur, epoch_id, nonfinite_snapshot, expected="0", observed="NaN",
                entry_authorization=False,
            )
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT "
            "(SELECT amount FROM accounting_journal_events WHERE id=%s), "
            "(SELECT amount FROM accounting_postings WHERE journal_event_id=%s), "
            "(SELECT expected_amount FROM account_reconciliation_runs WHERE id=%s), "
            "(SELECT observed_amount FROM account_reconciliation_runs WHERE id=%s), "
            "(SELECT difference FROM account_reconciliation_runs WHERE id=%s), "
            "(SELECT amount FROM accounting_daily_baselines WHERE id=%s)",
            (
                zero_event, zero_event, zero_reconciliation, zero_reconciliation,
                zero_reconciliation, zero_baseline,
            ),
        )
        assert cur.fetchone() == (Decimal("0"),) * 6
        cur.execute(
            "SELECT conname, pg_catalog.pg_get_constraintdef(oid) "
            "FROM pg_catalog.pg_constraint WHERE conname=ANY(%s) ORDER BY conname",
            ([
                "ck_accounting_daily_baseline_amount_finite",
                "ck_accounting_journal_amount_finite",
                "ck_accounting_posting_amount_finite",
                "ck_account_reconciliation_amounts_finite",
            ],),
        )
        constraints = cur.fetchall()
        assert len(constraints) == 4
        assert all("NaN" in definition and "Infinity" in definition for _, definition in constraints)


def test_live_reset_preview_expiry_is_finite_future_and_bounded(accounting_journal_pg) -> None:
    _, conn = accounting_journal_pg
    allocations, allocation_hash = _phase3_reset_allocation("PREVIEW-EXPIRY")
    reset_audit = {
        "allocation_version": 1,
        "allocation_config_hash": allocation_hash,
        "allocations": allocations,
    }
    with conn.cursor() as cur:
        pool_id, _ = _pool_epoch(cur, "preview-expiry-futures")
        cur.execute("SET ROLE accounting_manager")
        for identity, expiry in (
            ("past", "clock_timestamp()-interval '1 second'"),
            ("positive-infinity", "'infinity'::timestamptz"),
            ("negative-infinity", "'-infinity'::timestamptz"),
            ("over-bound", "clock_timestamp()+interval '15 minutes 1 second'"),
        ):
            with pytest.raises(
                Exception,
                match="reset preview requires finite expiry and allocation authority",
            ):
                cur.execute(
                    "SELECT public.create_accounting_reset_preview("
                    f"%s,'payload-{identity}','source-{identity}','operator-a',"
                    f"'token-{identity}',{expiry},%s::jsonb)",
                    (pool_id, json.dumps(reset_audit)),
                )
        cur.execute(
            "SELECT public.create_accounting_reset_preview("
            "%s,'payload-valid','source-valid','operator-a','token-valid',"
            "clock_timestamp()+interval '5 minutes',%s::jsonb)",
            (pool_id, json.dumps(reset_audit)),
        )
        preview_id = cur.fetchone()[0]
        cur.execute("RESET ROLE")
        for identity, expiry in (
            ("direct-infinity", "'infinity'::timestamptz"),
            ("direct-over-bound", "clock_timestamp()+interval '16 minutes'"),
        ):
            with pytest.raises(
                Exception, match="ck_account_reconciliation_preview_expiry",
            ):
                cur.execute(
                    "INSERT INTO account_reconciliation_runs "
                    "(pool_id,operation_kind,status,currency,asset,lifecycle_state,"
                    "preview_payload_hash,preview_source_hash,operator_identity,"
                    "preview_token_hash,expires_at) VALUES "
                    f"(%s,'RESET_PREVIEW','RECONSTRUCTING','USDT','USDT','PREVIEWED',"
                    f"'payload-{identity}','source-{identity}','operator-a',"
                    f"'token-{identity}',{expiry})",
                    (pool_id,),
                )
        cur.execute(
            "SELECT expires_at > created_at, expires_at <= created_at + interval '15 minutes', "
            "pg_catalog.isfinite(expires_at) "
            "FROM account_reconciliation_runs WHERE id=%s",
            (preview_id,),
        )
        assert cur.fetchone() == (True, True, True)
        cur.execute(
            "SELECT pg_catalog.pg_get_constraintdef(oid) FROM pg_catalog.pg_constraint "
            "WHERE conname='ck_account_reconciliation_preview_expiry'",
        )
        definition = cur.fetchone()[0]
        assert "15:00" in definition and "isfinite" in definition


def test_live_postings_have_journal_event_lookup_index(accounting_journal_pg) -> None:
    _, conn = accounting_journal_pg
    with conn.cursor() as cur:
        _, epoch_id = _pool_epoch(cur, "posting-index-futures")
        cur.execute("SET ROLE accounting_coordinator")
        event_id = _append(
            cur, epoch_id, None, "OPENING_ALLOCATION", "0",
            [_posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "0")],
            key="posting-index-event",
        )
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT indexdef FROM pg_catalog.pg_indexes "
            "WHERE schemaname='public' AND tablename='accounting_postings' "
            "AND indexname='ix_accounting_postings_journal_event_id'",
        )
        assert "USING btree (journal_event_id)" in cur.fetchone()[0]
        cur.execute("SET enable_seqscan=off")
        cur.execute(
            "EXPLAIN (COSTS OFF) SELECT * FROM accounting_postings WHERE journal_event_id=%s",
            (event_id,),
        )
        assert "ix_accounting_postings_journal_event_id" in "\n".join(
            row[0] for row in cur.fetchall()
        )


def test_live_journal_invariants_catalog_grants_and_safe_downgrade(accounting_journal_pg) -> None:
    name, conn = accounting_journal_pg
    allocations, allocation_hash = _phase3_reset_allocation("JOURNAL-COMPAT")
    reset_audit = {
        "allocation_version": 1,
        "allocation_config_hash": allocation_hash,
        "allocations": allocations,
    }
    with conn.cursor() as cur:
        futures_pool, futures_epoch = _pool_epoch(cur, "journal-futures")
        spot_pool, spot_epoch = _pool_epoch(cur, "journal-spot", "SPOT")
        reconciliation_snapshot = _snapshot(
            cur, futures_pool, futures_epoch, "journal-reconciliation",
            wallet="12.123456789012345678",
        )
        deposit_source = _venue_event(
            cur, futures_pool, futures_epoch, "deposit-1", "DEPOSIT",
            "12.123456789012345678",
        )
        deposit_posting = [_posting(
            "HOUSE", "HOUSE/RESERVE", "DEPOSIT", "12.123456789012345678"
        )]

        cur.execute("SET ROLE accounting_coordinator")
        event_id = _append(
            cur, futures_epoch, deposit_source, "DEPOSIT",
            "12.123456789012345678", deposit_posting, key="venue:deposit-1",
        )
        replayed = _append(
            cur, futures_epoch, deposit_source, "DEPOSIT",
            "12.123456789012345678", deposit_posting, key="venue:deposit-1",
        )
        assert replayed == event_id
        with pytest.raises(Exception, match="idempotent journal replay conflicts"):
            _append(
                cur, futures_epoch, deposit_source, "DEPOSIT", "12.0",
                [_posting("HOUSE", "HOUSE/RESERVE", "DEPOSIT", "12.0")],
                key="venue:deposit-1",
            )
        with pytest.raises(Exception, match="do not conserve"):
            _append(
                cur, futures_epoch, None, "OPENING_ALLOCATION", "1.0",
                [_posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "0.9")],
                key="unbalanced",
            )
        with pytest.raises(Exception, match="strategy posting must be quantized"):
            _append(
                cur, futures_epoch, None, "OPENING_ALLOCATION", "1.0004",
                [_posting("STRATEGY", "S3", "OPENING_ALLOCATION", "1.0004")],
                key="unquantized",
            )
        rounded = _append(
            cur, futures_epoch, None, "OPENING_ALLOCATION", "1.0004",
            [
                _posting("STRATEGY", "S3", "OPENING_ALLOCATION", "1.000"),
                _posting("HOUSE", "HOUSE/ROUNDING", "ROUNDING", "0.0004"),
            ],
            key="quantized-with-residual",
        )
        assert rounded
        with pytest.raises(Exception, match="posting domain"):
            _append(
                cur, futures_epoch, None, "OPENING_ALLOCATION", "1",
                [_posting("HOUSE", "HOUSE/RESERVE", "OPENING_ALLOCATION", "1", asset="BTC")],
                key="cross-domain",
            )
        wrong_cash_source = _venue_event(
            cur, futures_pool, futures_epoch, "commission-1", "COMMISSION", "-0.1"
        )
        with pytest.raises(Exception, match="cash movement type does not match"):
            _append(
                cur, futures_epoch, wrong_cash_source, "DEPOSIT", "-0.1",
                [_posting("HOUSE", "HOUSE/RESERVE", "DEPOSIT", "-0.1")],
                key="bad-cash-type",
            )
        spot_source = _venue_event(
            cur, spot_pool, spot_epoch, "spot-deposit-1", "DEPOSIT", "1.0"
        )
        with pytest.raises(Exception, match="source event does not match"):
            _append(
                cur, futures_epoch, spot_source, "DEPOSIT", "1.0",
                [_posting("HOUSE", "HOUSE/RESERVE", "DEPOSIT", "1.0")],
                key="cross-pool-source",
            )
        correction = _append(
            cur, futures_epoch, None, "CORRECTION", "-12.123456789012345678",
            [_posting(
                "HOUSE", "HOUSE/RESERVE", "DEPOSIT",
                "-12.123456789012345678",
            )],
            key="correction-1", compensates=event_id,
        )
        assert correction != event_id
        with pytest.raises(Exception, match="uq_accounting_journal_one_compensation"):
            _append(
                cur, futures_epoch, None, "CORRECTION", "-12.123456789012345678",
                [_posting(
                    "HOUSE", "HOUSE/RESERVE", "DEPOSIT",
                    "-12.123456789012345678",
                )],
                key="bad-correction", compensates=event_id,
            )
        with pytest.raises(Exception, match="permission denied"):
            cur.execute(
                "UPDATE accounting_journal_events SET amount=0 WHERE id=%s", (event_id,)
            )
        cur.execute("RESET ROLE")
        with pytest.raises(Exception, match="append-only"):
            cur.execute(
                "UPDATE accounting_journal_events SET amount=0 WHERE id=%s", (event_id,)
            )
        with pytest.raises(Exception, match="append-only"):
            cur.execute("DELETE FROM accounting_postings WHERE journal_event_id=%s", (event_id,))

        cur.execute(
            "SELECT count(*), sum(amount)::text FROM accounting_journal_events "
            "WHERE source_event_id=%s",
            (deposit_source,),
        )
        assert cur.fetchone() == (1, "12.123456789012345678")
        cur.execute(
            "SELECT table_name, column_name, numeric_precision, numeric_scale "
            "FROM information_schema.columns WHERE table_schema='public' AND ("
            "(table_name='accounting_journal_events' AND column_name='amount') OR "
            "(table_name='accounting_postings' AND column_name='amount') OR "
            "(table_name='account_reconciliation_runs' AND column_name IN "
            "('expected_amount','observed_amount','difference')) OR "
            "(table_name='accounting_daily_baselines' AND column_name='amount'))"
        )
        precision_rows = cur.fetchall()
        assert len(precision_rows) == 6
        assert all(row[2:] == (38, 18) for row in precision_rows)

        cur.execute("SET ROLE accounting_manager")
        cur.execute(
            "SELECT public.create_accounting_reset_preview("
            "%s,'payload-hash','source-hash','operator-a','token-hash',"
            "clock_timestamp()+interval '5 minutes',%s::jsonb)",
            (futures_pool, json.dumps(reset_audit)),
        )
        preview_id = cur.fetchone()[0]
        with pytest.raises(Exception, match="permission denied"):
            cur.execute("UPDATE account_reconciliation_runs SET preview_payload_hash='changed' WHERE id=%s", (preview_id,))
        cur.execute("RESET ROLE")
        with pytest.raises(Exception, match="immutable"):
            cur.execute(
                "UPDATE account_reconciliation_runs SET preview_payload_hash='changed' "
                "WHERE id=%s",
                (preview_id,),
            )

        cur.execute("SET ROLE accounting_coordinator")
        cur.execute(
            "SELECT public.consume_accounting_reset_preview("
            "%s,'payload-hash','source-hash','operator-a','token-hash')",
            (preview_id,),
        )
        assert cur.fetchone()[0] is True
        cur.execute(
            "SELECT public.consume_accounting_reset_preview("
            "%s,'payload-hash','source-hash','operator-a','token-hash')",
            (preview_id,),
        )
        assert cur.fetchone()[0] is False
        recon_id = _reconcile(
            cur, futures_epoch, reconciliation_snapshot,
            expected="12.123456789012345678",
            observed="12.123456789012345678",
            entry_authorization=False,
        )
        with pytest.raises(Exception):
            _reconcile(
                cur, futures_epoch, reconciliation_snapshot,
                expected="12", observed="12.123456789012345678",
                entry_authorization=True,
            )
        cur.execute(
            "SELECT public.record_accounting_daily_baseline("
            "%s,'2026-10-28','Asia/Dubai','USDT','USDT',"
            "12.123456789012345678,%s)",
            (futures_epoch, recon_id),
        )
        baseline_id = cur.fetchone()[0]
        assert baseline_id
        with pytest.raises(Exception, match="permission denied"):
            cur.execute(
                "SELECT public.set_accounting_metadata("
                "'accounting.risk_timezone','Asia/Dubai',clock_timestamp())"
            )
        cur.execute("RESET ROLE")
        with pytest.raises(Exception, match="append-only"):
            cur.execute(
                "UPDATE accounting_daily_baselines SET amount=0 WHERE id=%s",
                (baseline_id,),
            )
        cur.execute(
            "SELECT value FROM metadata WHERE strategy_id='__system__' "
            "AND key='accounting.risk_timezone'"
        )
        assert cur.fetchone()[0] == "Asia/Dubai"
        with pytest.raises(Exception, match="accounting metadata is function-managed"):
            cur.execute(
                "UPDATE metadata SET value='UTC' WHERE strategy_id='__system__' "
                "AND key='accounting.risk_timezone'"
            )

        for table in TABLES:
            for role in (
                "public", "strategy_user", "accounting_ingest",
                "accounting_reader", "accounting_reset_intent",
            ):
                cur.execute(
                    "SELECT has_table_privilege(%s,%s,'SELECT') OR "
                    "has_table_privilege(%s,%s,'INSERT') OR "
                    "has_table_privilege(%s,%s,'UPDATE') OR "
                    "has_table_privilege(%s,%s,'DELETE')",
                    (role, table, role, table, role, table, role, table),
                )
                assert cur.fetchone()[0] is False
            for role in ("accounting_manager", "relay_rw"):
                cur.execute("SELECT has_table_privilege(%s,%s,'SELECT')", (role, table))
                assert cur.fetchone()[0] is False
                cur.execute(
                    "SELECT has_table_privilege(%s,%s,'INSERT') OR "
                    "has_table_privilege(%s,%s,'UPDATE') OR "
                    "has_table_privilege(%s,%s,'DELETE')",
                    (role, table, role, table, role, table),
                )
                assert cur.fetchone()[0] is False
            cur.execute("SELECT has_table_privilege('accounting_coordinator',%s,'SELECT')", (table,))
            assert cur.fetchone()[0] is True
            cur.execute(
                "SELECT has_table_privilege('accounting_coordinator',%s,'INSERT') OR "
                "has_table_privilege('accounting_coordinator',%s,'UPDATE') OR "
                "has_table_privilege('accounting_coordinator',%s,'DELETE')",
                (table, table, table),
            )
            assert cur.fetchone()[0] is False
        for table in (
            "accounting_pools", "accounting_epochs", "venue_account_snapshots",
            "venue_account_events", "accounting_ingestion_watermarks",
        ):
            cur.execute(
                "SELECT has_table_privilege('accounting_manager',%s,'SELECT')",
                (table,),
            )
            assert cur.fetchone()[0] is False
        cur.execute("SET ROLE accounting_manager")
        with pytest.raises(Exception, match="permission denied"):
            cur.execute("SELECT count(*) FROM public.accounting_pools")
        cur.execute("SELECT * FROM public.read_accounting_manager_account_model()")
        assert cur.fetchone() is not None
        cur.execute("SELECT * FROM public.read_accounting_manager_health()")
        assert cur.fetchone() is not None
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT has_function_privilege('accounting_ingest',"
            "'public.append_accounting_journal_event(uuid,bigint,text,text,text,numeric,text,uuid,timestamp with time zone,jsonb)',"
            "'EXECUTE')"
        )
        assert cur.fetchone()[0] is True
        for role in (
            "public", "strategy_user", "accounting_manager", "relay_rw",
            "accounting_reader", "accounting_reset_intent",
        ):
            cur.execute(
                "SELECT has_function_privilege(%s,"
                "'public.append_accounting_journal_event(uuid,bigint,text,text,text,numeric,text,uuid,timestamp with time zone,jsonb)',"
                "'EXECUTE')",
                (role,),
            )
            assert cur.fetchone()[0] is False
        cur.execute(
            "SELECT has_function_privilege('accounting_coordinator',"
            "'public.append_accounting_journal_event(uuid,bigint,text,text,text,numeric,text,uuid,timestamp with time zone,jsonb)',"
            "'EXECUTE')"
        )
        assert cur.fetchone()[0] is True
        cur.execute(
            "SELECT has_function_privilege('accounting_reset_intent',"
            "'public.create_accounting_reset_preview(uuid,text,text,text,text,timestamp with time zone,jsonb)',"
            "'EXECUTE')"
        )
        assert cur.fetchone()[0] is True
        for role in (
            "public", "strategy_user", "relay_rw", "accounting_coordinator",
            "accounting_ingest", "accounting_reader",
        ):
            cur.execute(
                "SELECT has_function_privilege(%s,"
                "'public.create_accounting_reset_preview(uuid,text,text,text,text,timestamp with time zone,jsonb)',"
                "'EXECUTE')",
                (role,),
            )
            assert cur.fetchone()[0] is False
        cur.execute(
            "SELECT has_function_privilege('accounting_manager',"
            "'public.create_accounting_reset_preview(uuid,text,text,text,text,timestamp with time zone,jsonb)',"
            "'EXECUTE')"
        )
        assert cur.fetchone()[0] is True
        ingest_signatures = (
            "public.record_spot_account_reconciliation_run(uuid,text,text,bigint,"
            "numeric,numeric,timestamp with time zone,text,text,boolean)",
            "public.record_futures_account_reconciliation_with_settlement(uuid,text,"
            "text,bigint,numeric,timestamp with time zone,timestamp with time zone,boolean)",
            "public.consume_accounting_reset_preview(uuid,text,text,text,text)",
            "public.finish_accounting_reset_preview(uuid,text,text,text)",
            "public.record_accounting_daily_baseline(uuid,date,text,text,text,numeric,uuid)",
        )
        for signature in ingest_signatures:
            for role in ("accounting_ingest", "accounting_coordinator"):
                cur.execute(
                    "SELECT has_function_privilege(%s,%s,'EXECUTE')",
                    (role, signature),
                )
                assert cur.fetchone()[0] is True
            for role in (
                "public", "strategy_user", "accounting_manager", "relay_rw",
                "accounting_reader", "accounting_reset_intent",
            ):
                cur.execute(
                    "SELECT has_function_privilege(%s,%s,'EXECUTE')",
                    (role, signature),
                )
                assert cur.fetchone()[0] is False
        for role in ("accounting_ingest", "accounting_coordinator"):
            cur.execute(
                "SELECT has_function_privilege(%s,"
                "'public.set_accounting_metadata(text,text,timestamp with time zone)',"
                "'EXECUTE')",
                (role,),
            )
            assert cur.fetchone()[0] is False
        cur.execute(
            "SELECT has_function_privilege('accounting_coordinator',"
            "'public.initialize_accounting_risk_timezone(text)','EXECUTE')"
        )
        assert cur.fetchone()[0] is True
        cur.execute(
            "SELECT bool_and(p.prosecdef) AND bool_and("
            "p.proconfig @> ARRAY['search_path=pg_catalog, public, pg_temp']) "
            "FROM pg_catalog.pg_proc p JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='public' AND p.proname=ANY(%s)",
            ([
                "append_accounting_journal_event",
                "record_spot_account_reconciliation_run",
                "record_futures_account_reconciliation_with_settlement",
                "advance_accounting_ingestion_watermark",
                "create_accounting_reset_preview",
                "consume_accounting_reset_preview",
                "finish_accounting_reset_preview",
                "read_accounting_spot_universe_coverage",
                "read_accounting_manager_account_model",
                "read_accounting_manager_health",
                "record_accounting_daily_baseline",
                "set_accounting_metadata",
            ],),
        )
        assert cur.fetchone()[0] is True

    populated = _manager_alembic(name, "downgrade 011_accounting_observation")
    assert populated.returncode != 0
    assert "refusing downgrade 014: strategy accounting evidence exists" in (
        populated.stdout + populated.stderr
    )

    with conn.cursor() as cur:
        cur.execute("SET session_replication_role = replica")
        cur.execute(
            "UPDATE account_reconciliation_runs SET reset_allocation_config=NULL"
        )
        cur.execute("SET session_replication_role = origin")
    phase3_downgraded = _manager_alembic(name, "downgrade 013_accounting_transfer_type")
    assert phase3_downgraded.returncode == 0, (
        phase3_downgraded.stdout + phase3_downgraded.stderr
    )
    journal_populated = _manager_alembic(name, "downgrade 011_accounting_observation")
    assert journal_populated.returncode != 0
    assert "refusing downgrade 012: accounting journal evidence exists" in (
        journal_populated.stdout + journal_populated.stderr
    )

    with conn.cursor() as cur:
        # Empty this disposable fixture under the superuser-only replication
        # bypass; production evidence has no deletion path by design.
        cur.execute("SET session_replication_role = replica")
        cur.execute(
            "DELETE FROM metadata WHERE strategy_id='__system__' "
            "AND key LIKE 'accounting.%' AND key <> 'accounting.risk_timezone'"
        )
        cur.execute(
            "TRUNCATE accounting_postings, accounting_journal_events, "
            "accounting_daily_baselines, account_reconciliation_runs, "
            "accounting_ingestion_watermarks, venue_account_events, "
            "venue_account_snapshots, accounting_epochs, accounting_pools CASCADE"
        )
        cur.execute("SET session_replication_role = origin")
    downgraded = _manager_alembic(name, "downgrade 011_accounting_observation")
    assert downgraded.returncode == 0, downgraded.stdout + downgraded.stderr
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='public' AND tablename=ANY(%s)",
            (list(TABLES),),
        )
        assert cur.fetchone()[0] == 0
        cur.execute(
            "SELECT value FROM metadata WHERE strategy_id='__system__' "
            "AND key='accounting.risk_timezone'"
        )
        persisted_timezone = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO accounting_pools "
            "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,"
            "eligibility_state) VALUES "
            "('downgraded-bootstrap','BINANCE','downgraded-account','FUTURES',"
            "'USDT','SINGLE_ASSET','RECONSTRUCTING') RETURNING id"
        )
        pool_id = cur.fetchone()[0]
        cur.execute("SET ROLE accounting_coordinator")
        cur.execute(
            "SELECT id,state FROM public.ensure_approved_accounting_epoch(%s)",
            (pool_id,),
        )
        epoch_id, state = cur.fetchone()
        assert state == "RECONSTRUCTING"
        cur.execute("RESET ROLE")
        cur.execute(
            "SELECT risk_timezone FROM accounting_epochs WHERE id=%s",
            (epoch_id,),
        )
        assert cur.fetchone() == (persisted_timezone,)
