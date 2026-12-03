"""Disposable PostgreSQL-backed manager/UI release-gate fixture.

This shared test-only server boots a uniquely named fresh-initdb container,
applies Alembic to head, provisions restricted manager roles, and serves both
accounting and identity-repair routes. It never connects to a deployed database.
"""

from __future__ import annotations

import hashlib
import json
import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import signal
import subprocess
import sys
import time
import types
import uuid


ROOT = Path(__file__).resolve().parents[2]
INIT_DIR = ROOT / "postgres" / "init"
CONTAINER = f"nt-manager-ui-{os.getpid()}-{uuid.uuid4().hex[:8]}"
POSTGRES_PASSWORD = "identity-repair-manager-ui-gate"
MANAGER_PASSWORD = "identity-repair-manager-role-gate"
ACCOUNTING_PASSWORD = "accounting-manager-role-gate"
DB_NAME = "nt_trading"
DB_USER = "nt_trading_ops"
IMAGE = os.environ.get("NT_V3_PG_IMAGE", "nt-v3-postgres:16-pgbr")
MANAGER_IMAGE = os.environ.get("NT_V3_MANAGER_IMAGE", "nt-v3-manager:latest")
FIXTURE_TOKEN = os.environ.get(
    "MANAGER_UI_FIXTURE_TOKEN", os.environ.get("IR_UI_FIXTURE_TOKEN", "")
)
PNL_MISATTRIBUTION_FIXTURE = (
    os.environ.get("NUI_PNL_MISATTRIBUTION_FIXTURE") == "1"
)
if not FIXTURE_TOKEN or FIXTURE_TOKEN.strip() != FIXTURE_TOKEN:
    raise RuntimeError("MANAGER_UI_FIXTURE_TOKEN must be a nonempty exact string")

os.environ.setdefault("NAUTILUS_UI_PASSWORD", "db-gate-password")
os.environ.setdefault("NAUTILUS_UI_SECRET", "identity-repair-db-ui-gate-secret")
os.environ.setdefault("ACCOUNTING_MODE", "display")
sys.path.insert(0, str(ROOT))

_mock_accounting_fingerprint = "f" * 64
_mock_account_uid = 123456789
_mock_account_source_event_time_ms = 1

# A third-party regular ``tests`` package can otherwise shadow this repository's
# namespace package under some Python installations.
tests_package = types.ModuleType("tests")
tests_package.__path__ = [str(ROOT / "tests")]
sys.modules["tests"] = tests_package

import psycopg2  # noqa: E402
import uvicorn  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.responses import HTMLResponse, JSONResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from nui.manager.accounting_admin import (  # noqa: E402
    AccountingAdminService,
    AccountingAdminTransport,
    canonical_capital_target_vector,
)
from nui.manager.identity_repair import IdentityRepairManagerTransport  # noqa: E402
from nui.manager import auth as auth_module  # noqa: E402
from nui.manager import manager as manager_module  # noqa: E402
from nui.manager.routers.auth import router as auth_router  # noqa: E402
from nui.manager.routers import accounting as accounting_router  # noqa: E402
from nui.manager.routers import diagnostics as diagnostics_router  # noqa: E402
from nui.manager.routers import identity_repairs as identity_router  # noqa: E402
from nui.manager.routers import reports as reports_router  # noqa: E402
from nui.manager.ui_assets import _get_dashboard_html  # noqa: E402
from nui.sdk.identity_repair_observation import (  # noqa: E402
    record_identity_repair_observation,
)
from nui.sdk.settings import get_settings  # noqa: E402
from nui.sdk.accounting_types import (  # noqa: E402
    FuturesAccountObservation,
    SpotAccountObservation,
)

from nui.sdk.venue_binance import accounting_account_fingerprint  # noqa: E402
from tests.test_reconciliation_identity_repair_pg import (  # noqa: E402
    _fresh_observation_request,
    _insert_live_trade,
)

# This process cannot start without the exact per-run fixture token validated
# above. Permit the mandatory UI scenarios to create independent authenticated
# browser contexts without weakening the production five-attempt limit.
assert FIXTURE_TOKEN
auth_module._LOGIN_MAX_ATTEMPTS = max(auth_module._LOGIN_MAX_ATTEMPTS, 50)


def _docker(*args: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _cleanup_container() -> None:
    _docker("container", "stop", CONTAINER, timeout=30)
    _docker("container", "rm", "--volumes", CONTAINER, timeout=30)


def _upgrade_to_alembic_head(admin_dsn: str) -> None:
    del admin_dsn  # Migration container shares the throwaway PG network namespace.
    migration_dsn = (
        f"postgresql://{DB_USER}:{POSTGRES_PASSWORD}@127.0.0.1:5432/{DB_NAME}"
    )
    result = _docker(
        "run", "--rm", "--network", f"container:{CONTAINER}",
        "-e", f"TRADING_OPS_DSN={migration_dsn}",
        "-e", "TRADING_OPS_DSN_FILE=",
        "-e", "POSTGRES_DSN_FILE=",
        "-v", f"{ROOT / 'alembic'}:/app/alembic:ro",
        "--entrypoint", "sh", MANAGER_IMAGE,
        "-c", "alembic -c /app/alembic/alembic.ini upgrade head",
        timeout=180,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "alembic upgrade head failed:\n" + (result.stdout + result.stderr)[-12000:]
        )


def _adapt_identity_command_for_head_schema(admin) -> None:
    """Keep the pre-existing identity fixture working at migration 005+.

    Frozen init revision 58 writes ``issued_epoch`` (float), while migration
    005 changes ``nui_commands.issued_at`` to timestamptz. Task 5 does not own
    either historical artifact, so the disposable fixture adapts only its local
    function definition after reaching head.
    """
    signature = (
        "public.create_reconciliation_identity_repair_command"
        "(bigint,bigint,text)"
    )
    with admin.cursor() as cursor:
        cursor.execute("SELECT pg_get_functiondef(%s::regprocedure)", (signature,))
        definition = cursor.fetchone()[0]
        needle = "\n        issued_epoch,\n"
        if definition.count(needle) != 1:
            raise RuntimeError("identity command fixture function shape changed")
        cursor.execute(definition.replace(needle, "\n        to_timestamp(issued_epoch),\n"))


class _FixturePool:
    def __init__(self, dsn: str):
        self.dsn = dsn

    @contextmanager
    def connection(self):
        connection = psycopg2.connect(self.dsn, connect_timeout=10)
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


class _FixtureRevocationStore:
    """Process-local revocation semantics for this disposable UI fixture."""

    def __init__(self):
        self._revoked: set[str] = set()

    def exists(self, key: str) -> bool:
        return key in self._revoked

    def setex(self, key: str, _ttl: int, _value: str) -> None:
        self._revoked.add(key)


def _seed_reset_capital_authority(
    cursor, *, pool_id, epoch_id, pool_key: str,
    baseline: Decimal, source_fresh_at: datetime,
) -> None:
    """Seed one real fixed-capital roster for the disposable reset UI flow."""
    strategy_id = "RESET-COMPAT"
    target_text = "100.000"
    targets = [{
        "strategy_id": strategy_id,
        "target_realized_wallet": target_text,
    }]
    vector = canonical_capital_target_vector(
        capital_version=1,
        targets=targets,
    )
    policy = {
        "allocation_pct": None,
        "compounding": "realized_only",
        "compounding_enabled": False,
        "pool": pool_key,
        "safety_buffer_pct": "0.00",
        "sizing_basis": "realized_wallet",
        "slicing": {
            "fraction": None,
            "mode": "equal_max_open_trade_fraction",
        },
    }
    policy_hash = hashlib.sha256(
        json.dumps(policy, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    metadata = (
        ("config_capital_pool", pool_key),
        ("config_capital_allocation_pct", ""),
        ("config_capital_compounding", "realized_only"),
        ("config_capital_compounding_enabled", "false"),
        ("config_capital_safety_buffer_pct", "0.00"),
        ("config_capital_sizing_basis", "realized_wallet"),
        ("config_capital_slicing_mode", "equal_max_open_trade_fraction"),
        ("config_capital_slicing_fraction", ""),
        ("config_capital_policy_hash", policy_hash),
    )
    cursor.execute(
        "INSERT INTO metadata(strategy_id,key,value,updated_at) VALUES "
        + ",".join(["(%s,%s,%s,%s)"] * len(metadata))
        + " ON CONFLICT(strategy_id,key) DO UPDATE SET "
        "value=EXCLUDED.value,updated_at=EXCLUDED.updated_at",
        tuple(
            item
            for key, value in metadata
            for item in (strategy_id, key, value, source_fresh_at)
        ),
    )
    house_reserve = baseline - Decimal(target_text)
    cursor.execute(
        "UPDATE accounting_epochs SET allocation_config_hash=%s,"
        "capital_adjustment_version=0,capital_adjustment_hash=NULL,"
        "tie_out_evidence=COALESCE(tie_out_evidence,'{}'::jsonb)||%s::jsonb "
        "WHERE id=%s",
        (
            vector["capital_hash"],
            json.dumps({
                "allocation_basis": "FIXED_AMOUNT",
                "capital_version": 1,
                "allocation_config_hash": vector["capital_hash"],
                "opening_total": target_text,
                "capital_risk_policy": {
                    "freshness_max_age_ms": 30000,
                    "metadata_max_age_ms": 900000,
                    "house_reserve_floor": format(house_reserve, "f"),
                    "pool_safety_buffer": "0.000",
                },
            }, separators=(",", ":")),
            epoch_id,
        ),
    )

    def append_event(event_type: str, identity: str, postings: list[dict]) -> str:
        cursor.execute(
            "SELECT public.append_accounting_journal_event("
            "%s,NULL,%s,'USDT','USDT',0,%s,NULL,%s,%s::jsonb)",
            (
                epoch_id,
                event_type,
                identity,
                source_fresh_at,
                json.dumps(postings, separators=(",", ":")),
            ),
        )
        return str(cursor.fetchone()[0])

    reserve_event = f"ui-reset-reserve-{uuid.uuid4()}"
    append_event(
        "CAPITAL_TRANSFER",
        reserve_event,
        [
            {
                "currency": "USDT", "asset": "USDT",
                "account_scope": "HOUSE", "account_key": "HOUSE/UNATTRIBUTED",
                "component": "CAPITAL_TRANSFER", "amount": format(-baseline, "f"),
            },
            {
                "currency": "USDT", "asset": "USDT",
                "account_scope": "HOUSE", "account_key": "HOUSE/RESERVE",
                "component": "CAPITAL_TRANSFER", "amount": format(baseline, "f"),
            },
        ],
    )
    opening_event = append_event(
        "OPENING_ALLOCATION",
        f"ui-reset-opening-{uuid.uuid4()}",
        [
            {
                "currency": "USDT", "asset": "USDT",
                "account_scope": "STRATEGY", "account_key": strategy_id,
                "component": "OPENING_ALLOCATION", "amount": target_text,
            },
            {
                "currency": "USDT", "asset": "USDT",
                "account_scope": "HOUSE", "account_key": "HOUSE/RESERVE",
                "component": "OPENING_ALLOCATION", "amount": f"-{target_text}",
            },
        ],
    )
    cursor.execute(
        "SELECT set_config('nt.accounting_reset_allocation_activation','on',false)"
    )
    try:
        cursor.execute(
            "INSERT INTO strategy_capital_allocations("
            "pool_id,epoch_id,pool_key,strategy_id,allocation_pct,allocation_version,"
            "allocation_config_hash,allocation_basis,activation_state,"
            "activation_journal_event_id,opening_allocation,approved_capital_transfers,"
            "frozen_safety_buffer_pct,capital_policy_hash,effective_at,activated_at,"
            "actor,reason,audit_identity) VALUES("
            "%s,%s,%s,%s,NULL,1,%s,'FIXED_AMOUNT','ACTIVE',%s,%s,0,0,%s,"
            "%s,%s,'ui-fixture','fixed reset UI authority',%s)",
            (
                pool_id,
                epoch_id,
                pool_key,
                strategy_id,
                vector["capital_hash"],
                opening_event,
                Decimal(target_text),
                policy_hash,
                source_fresh_at,
                source_fresh_at,
                f"ui-reset-allocation-{uuid.uuid4()}",
            ),
        )
    finally:
        cursor.execute(
            "SELECT set_config('nt.accounting_reset_allocation_activation','off',false)"
        )


def _insert_accounting_scenario(admin, scenario: str):
    global _mock_accounting_fingerprint, _mock_account_source_event_time_ms
    global _mock_account_uid
    if scenario not in {"fresh", "stale", "reconstructing", "missing", "zero", "invalid_mode"}:
        raise ValueError(f"unsupported accounting scenario: {scenario}")
    now = datetime.now(timezone.utc)
    is_reconstructing = scenario == "reconstructing"
    account_mode = "MULTI_ASSET" if scenario == "invalid_mode" else "SINGLE_ASSET"
    eligibility = (
        "INELIGIBLE" if scenario == "invalid_mode"
        else "RECONSTRUCTING" if is_reconstructing else "ELIGIBLE"
    )
    epoch_state = "RECONSTRUCTING" if is_reconstructing else "ACTIVE"
    freshness = {
        "stale": "STALE",
        "reconstructing": "RECONSTRUCTING",
        "invalid_mode": "INVALID_MODE",
    }.get(scenario, "FRESH")
    observed_at = now - timedelta(minutes=2) if scenario == "stale" else now
    wallet = Decimal("0") if scenario == "zero" else Decimal("421.123456789012345678")
    margin = Decimal("0") if scenario == "zero" else Decimal("425.987654321098765432")
    available = Decimal("0") if scenario == "zero" else Decimal("389.250000000000000001")
    unrealized = Decimal("0") if scenario == "zero" else Decimal("4.500000000000000001")
    token = uuid.uuid4().hex
    _mock_account_uid = int(token[:15], 16) + 1
    _mock_account_source_event_time_ms = int(now.timestamp() * 1000)
    _mock_accounting_fingerprint = accounting_account_fingerprint(
        account_uid=_mock_account_uid,
    )

    pool_key = f"ui-{scenario}-{token}"
    with admin.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO accounting_pools
                (pool_key, venue, account_fingerprint, pool_kind, asset,
                 account_mode, position_mode, eligibility_state,
                 ineligibility_reason, updated_at)
            VALUES (%s, 'BINANCE', %s, 'FUTURES', 'USDT', %s, 'HEDGE', %s, %s, %s)
            RETURNING id
            """,
            (
                pool_key,
                _mock_accounting_fingerprint,
                account_mode,
                eligibility,
                "fixture invalid mode" if scenario == "invalid_mode" else None,
                now,
            ),
        )
        pool_id = cursor.fetchone()[0]
        cursor.execute(
            """
            INSERT INTO accounting_epochs
                (pool_id, state, is_reconstructed, reconstruction_method,
                 cutoff_at, risk_timezone, actor, reason)
            VALUES (%s, %s, %s, %s, %s, 'UTC', 'ui-fixture', %s)
            RETURNING id
            """,
            (
                pool_id,
                epoch_state,
                is_reconstructing,
                "VENUE_INCOME_REPLAY" if is_reconstructing else "SIGNED_BASELINE",
                now - timedelta(days=1),
                f"{scenario} screenshot flow",
            ),
        )
        epoch_id = cursor.fetchone()[0]
        if scenario != "missing":
            cursor.execute(
                """
                INSERT INTO venue_account_snapshots
                    (pool_id, epoch_id, source_endpoint, source_event_time,
                     fetched_at, coordinator_revision, raw_payload_hash,
                     account_mode, position_mode, freshness_state, asset,
                     wallet_balance, total_margin_balance,
                     total_unrealized_profit, available_balance, raw_payload)
                VALUES (%s, %s, '/fapi/v2/account', %s, %s, 'ui-fixture', %s,
                        %s, 'HEDGE', %s, 'USDT', %s, %s, %s, %s, '{}'::jsonb)
                RETURNING id
                """,
                (
                    pool_id,
                    epoch_id,
                    observed_at,
                    observed_at,
                    f"snapshot-{token}",
                    account_mode,
                    freshness,
                    wallet,
                    margin,
                    unrealized,
                    available,
                ),
            )
            snapshot_id = cursor.fetchone()[0]
            if scenario == "fresh":
                cursor.execute(
                    "SELECT public.record_account_reconciliation_run("
                    "%s,'USDT','USDT',%s,%s,%s,%s,%s,'HEALTHY',FALSE)",
                    (
                        epoch_id,
                        snapshot_id,
                        wallet,
                        wallet,
                        observed_at,
                        f"ui-fixture-{token}",
                    ),
                )
                if get_settings().strategy_accounting_mode == "display":
                    _seed_reset_capital_authority(
                        cursor,
                        pool_id=pool_id,
                        epoch_id=epoch_id,
                        pool_key=pool_key,
                        baseline=wallet,
                        source_fresh_at=observed_at,
                    )
        if scenario not in {"missing", "zero"}:
            for event_type, amount in (
                ("REALIZED_PNL", Decimal("-10")),
                ("FUNDING_FEE", Decimal("1")),
                ("COMMISSION", Decimal("-0.5")),
            ):
                cursor.execute(
                    """
                    INSERT INTO venue_account_events
                        (pool_id, epoch_id, source_endpoint, event_type, asset,
                         venue_identity, event_time, fetched_at, amount,
                         raw_payload_hash, raw_payload)
                    VALUES (%s, %s, '/fapi/v1/income', %s, 'USDT', %s, %s, %s,
                            %s, %s, '{}'::jsonb)
                    """,
                    (
                        pool_id,
                        epoch_id,
                        event_type,
                        f"{event_type}-{token}",
                        now,
                        now,
                        amount,
                        f"event-{event_type}-{token}",
                    ),
                )

    return pool_id


def _insert_pnl_misattribution_scenario(admin) -> None:
    """Seed only the disposable database with the reviewed incident shape."""
    now = datetime.now(timezone.utc)
    with admin.cursor() as cursor:
        cursor.execute(
            """
            UPDATE live_trades
               SET status = 'closed', exit_ts = %s,
                   pnl_usdt = -17.25, pnl_usdt_num = -17.25,
                   pnl_currency = 'USDT'
             WHERE strategy_id = 'S8'
            """,
            (now,),
        )
        # live_trades defaults can turn omitted derived-PnL columns into a
        # fabricated zero as schemas evolve. Unknown fixtures must explicitly
        # persist SQL NULL in both legacy and exact PnL columns.
        cursor.execute(
            """
            INSERT INTO live_trades (
                strategy_id, symbol, venue, side, pos_dir, direction,
                entry_price, qty, entry_ts, exit_ts,
                pnl_usdt, pnl_usdt_num, status,
                nt_position_id, opening_order_id
            ) VALUES (
                'S8', 'ETHUSDT', 'BINANCE', 'buy', 1, 'long',
                100, 1, %s - interval '30 minutes', %s,
                NULL, NULL, 'closed',
                'ui-unknown-realized-pnl', 'ui-unknown-realized-pnl-open'
            )
            """,
            (now, now),
        )
        cursor.execute(
            """
            INSERT INTO nt_core_portfolio_snapshots (
                strategy_id, account_id, currency, realized_pnl,
                unrealized_pnl, total_pnl, net_exposure, stale,
                source, ts_calculated, created_at
            ) VALUES (
                'S8', 'shared-demo-account', 'USDT',
                -1229.879724870000, -351.640760820000,
                -1581.520485690000, 281.618590000000, FALSE,
                'nt_core_reconciled_portfolio_unscoped', %s, %s
            )
            """,
            (int(now.timestamp() * 1_000_000_000), now),
        )

    _insert_accounting_scenario(admin, "stale")


def _mock_futures_account() -> FuturesAccountObservation:
    """Deterministic signed-source-shaped evidence; never reads Binance."""
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    return FuturesAccountObservation(
        source="mock_signed_binance_futures_account",
        asset="USDT",
        wallet_balance=Decimal("421.123456789012345678"),
        total_margin_balance=Decimal("425.987654321098765432"),
        total_unrealized_profit=Decimal("4.500000000000000001"),
        available_balance=Decimal("389.250000000000000001"),
        account_mode="single_asset",
        position_mode="hedge",
        single_asset_eligible=True,
        source_event_time_ms=_mock_account_source_event_time_ms,
        fetched_at_ms=now_ms,
        raw_payload_hash="a" * 64,
    )


def _mock_spot_account() -> SpotAccountObservation:
    """Signed identity evidence paired to the disposable fixture pool."""
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    return SpotAccountObservation(
        account_uid=_mock_account_uid,
        source="mock_signed_binance_spot_account",
        asset="USDT",
        usdt_free=Decimal("0"),
        usdt_locked=Decimal("0"),
        inventory=(),
        source_event_time_ms=now_ms,
        fetched_at_ms=now_ms,
        raw_payload_hash="b" * 64,
    )


def _start_database():
    run = _docker(
        "run",
        "-d",
        "--name",
        CONTAINER,
        "--label",
        "codex.identity-repair-test=true",
        "--label",
        f"codex.identity-repair-test-run={FIXTURE_TOKEN}",
        "-e",
        f"POSTGRES_DB={DB_NAME}",
        "-e",
        f"POSTGRES_USER={DB_USER}",
        "-e",
        f"POSTGRES_PASSWORD={POSTGRES_PASSWORD}",
        "-e",
        "PGDATA=/var/lib/postgresql/data/pgdata",
        "-p",
        "127.0.0.1::5432",
        "-v",
        f"{INIT_DIR}:/docker-entrypoint-initdb.d:ro",
        IMAGE,
        "postgres",
    )
    if run.returncode != 0:
        raise RuntimeError(f"docker run failed: {run.stderr}")

    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        status = _docker("inspect", "-f", "{{.State.Status}}", CONTAINER)
        if status.stdout.strip() == "exited":
            logs = _docker("logs", CONTAINER).stdout
            raise RuntimeError(f"throwaway PostgreSQL exited:\n{logs[-8000:]}")
        ready = _docker(
            "exec",
            CONTAINER,
            "pg_isready",
            "-U",
            DB_USER,
            "-d",
            DB_NAME,
        )
        logs = _docker("logs", CONTAINER)
        if ready.returncode == 0 and "PostgreSQL init process complete" in (
            logs.stdout + logs.stderr
        ):
            break
        time.sleep(0.5)
    else:
        raise RuntimeError("throwaway PostgreSQL init timed out")

    port = _docker(
        "inspect",
        "-f",
        '{{(index (index .NetworkSettings.Ports "5432/tcp") 0).HostPort}}',
        CONTAINER,
    ).stdout.strip()
    if not port:
        raise RuntimeError("throwaway PostgreSQL has no mapped port")
    admin_dsn = (
        f"postgresql://{DB_USER}:{POSTGRES_PASSWORD}@127.0.0.1:{port}/{DB_NAME}"
    )
    os.environ["TRADING_OPS_DSN"] = admin_dsn
    admin = psycopg2.connect(admin_dsn, connect_timeout=10)
    admin.autocommit = True

    _upgrade_to_alembic_head(admin_dsn)
    with admin.cursor() as cursor:
        cursor.execute(
            "SELECT public.initialize_accounting_risk_timezone('UTC')"
        )
    _adapt_identity_command_for_head_schema(admin)

    trade_id = _insert_live_trade(
        admin,
        current_position_id="journal-observation-1",
    )
    observation = psycopg2.connect(admin_dsn, connect_timeout=10)
    observation.autocommit = False
    try:
        with observation.cursor() as cursor:
            cursor.execute("SET ROLE strategy_user")
        result = record_identity_repair_observation(
            observation,
            _fresh_observation_request(journal_trade_id=trade_id),
        )
    finally:
        observation.close()

    with admin.cursor() as cursor:
        cursor.execute(
            "SELECT transition_reconciliation_identity_repair_lifecycle("
            "%s, 1, 'detected', 'needs_decision', 'test:db-ui-gate')",
            (result["repair_id"],),
        )
        cursor.execute(
            "ALTER ROLE identity_repair_manager LOGIN PASSWORD %s",
            (MANAGER_PASSWORD,),
        )
        cursor.execute(
            "ALTER ROLE accounting_manager LOGIN PASSWORD %s",
            (ACCOUNTING_PASSWORD,),
        )

    if PNL_MISATTRIBUTION_FIXTURE:
        _insert_pnl_misattribution_scenario(admin)

    manager_dsn = (
        "postgresql://identity_repair_manager:"
        f"{MANAGER_PASSWORD}@127.0.0.1:{port}/{DB_NAME}"
    )
    accounting_dsn = (
        "postgresql://accounting_manager:"
        f"{ACCOUNTING_PASSWORD}@127.0.0.1:{port}/{DB_NAME}"
    )
    return admin, admin_dsn, manager_dsn, accounting_dsn, result["repair_id"]


def _build_app(admin, admin_dsn: str, manager_dsn: str, accounting_dsn: str, repair_id: int) -> FastAPI:
    transport = IdentityRepairManagerTransport(dsn_loader=lambda: manager_dsn)
    identity_router.set_identity_repair_transport_for_tests(transport)
    accounting_transport = AccountingAdminTransport(dsn_loader=lambda: accounting_dsn)
    accounting_service = AccountingAdminService(
        transport=accounting_transport,
        fetch_futures_account=_mock_futures_account,
        fetch_spot_account=_mock_spot_account,
        fetch_positions=lambda **_kwargs: [],
        fetch_open_orders=lambda **_kwargs: [],
        account_fingerprint=accounting_account_fingerprint,
    )
    accounting_router.set_accounting_service_for_tests(accounting_service)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount(
        "/static",
        StaticFiles(directory=str(ROOT / "nui" / "manager" / "static")),
        name="static",
    )
    app.include_router(auth_router)
    app.include_router(identity_router.router)
    app.include_router(accounting_router.router)
    app.include_router(diagnostics_router.router)
    app.include_router(reports_router.router)
    manager_module._pg_conn = _FixturePool(admin_dsn)
    manager_module._pg_accounting_conn = _FixturePool(accounting_dsn)
    manager_module._redis_revoke = _FixtureRevocationStore()
    manager_module._revoke_degraded_since = None
    manager_module._revoke_healthy_since = None
    manager_module._revoke_degraded_alerted = False

    @app.get("/__fixture/identity")
    def fixture_identity():
        settings = get_settings()
        return {
            "fixture_token": FIXTURE_TOKEN,
            "capital_reservation_mode": settings.capital_reservation_mode,
            "strategy_accounting_display_max_age_seconds": (
                settings.strategy_accounting_display_max_age_seconds
            ),
        }

    @app.get("/", response_class=HTMLResponse)
    def dashboard():
        html = _get_dashboard_html().replace(
            "https://unpkg.com/react@18.3.1/umd/react.development.js",
            "/static/vendor/react.development.js",
        ).replace(
            "https://unpkg.com/react-dom@18.3.1/umd/react-dom.development.js",
            "/static/vendor/react-dom.development.js",
        )
        return HTMLResponse(html)

    @app.get("/__fixture/state")
    def fixture_state():
        manager_check = psycopg2.connect(manager_dsn, connect_timeout=10)
        manager_check.autocommit = True
        try:
            with manager_check.cursor() as cursor:
                cursor.execute(
                    "SELECT current_user, "
                    "has_table_privilege(current_user, "
                    "'reconciliation_identity_repairs', 'SELECT')",
                )
                manager_role, direct_table_select = cursor.fetchone()
        finally:
            manager_check.close()
        with admin.cursor() as cursor:
            cursor.execute(
                "SELECT auto_enqueue_enabled "
                "FROM reconciliation_identity_repair_control WHERE singleton",
            )
            auto_enqueue = cursor.fetchone()[0]
            cursor.execute(
                "SELECT count(*), min(status), min(lifecycle_state) "
                "FROM nui_commands "
                "WHERE command='rebind_position_identity' "
                "AND identity_repair_id=%s",
                (repair_id,),
            )
            command_count, status, lifecycle = cursor.fetchone()
        accounting_check = psycopg2.connect(accounting_dsn, connect_timeout=10)
        accounting_check.autocommit = True
        try:
            with accounting_check.cursor() as cursor:
                cursor.execute(
                    "SELECT current_user, has_table_privilege(current_user, "
                    "'venue_account_snapshots', 'SELECT'), "
                    "has_function_privilege(current_user, "
                    "'public.read_accounting_manager_account_model()', 'EXECUTE')",
                )
                (
                    accounting_role, accounting_snapshot_select,
                    accounting_result_function_execute,
                ) = cursor.fetchone()
        finally:
            accounting_check.close()
        return {
            "manager_role": manager_role,
            "direct_repair_table_select": direct_table_select,
            "auto_enqueue_enabled": auto_enqueue,
            "command_count": command_count,
            "command_status": status,
            "command_lifecycle": lifecycle,
            "accounting_role": accounting_role,
            "accounting_snapshot_select": accounting_snapshot_select,
            "accounting_result_function_execute": accounting_result_function_execute,
        }

    @app.post("/__fixture/accounting/{scenario}")
    def fixture_accounting(scenario: str):
        pool_id = _insert_accounting_scenario(admin, scenario)
        return {"scenario": scenario, "pool_id": str(pool_id)}

    @app.get("/__fixture/accounting-reset-state")
    def fixture_accounting_reset_state():
        with admin.cursor() as cursor:
            cursor.execute(
                """
                SELECT lifecycle_state
                  FROM public.account_reconciliation_runs
                 WHERE operation_kind = 'RESET_PREVIEW'
                 ORDER BY created_at DESC
                 LIMIT 1
                """
            )
            preview = cursor.fetchone()
            cursor.execute(
                """
                SELECT state
                  FROM public.accounting_epochs
                 WHERE reconstruction_method = 'EXPLICIT_BINANCE_RESET'
                 ORDER BY created_at DESC
                 LIMIT 1
                """
            )
            epoch = cursor.fetchone()
            cursor.execute(
                """
                SELECT entry_authorization_enabled
                  FROM public.account_reconciliation_runs
                 WHERE operation_kind = 'RECONCILIATION'
                 ORDER BY created_at DESC
                 LIMIT 1
                """
            )
            reconciliation = cursor.fetchone()
        return {
            "preview_state": preview[0] if preview else None,
            "epoch_state": epoch[0] if epoch else None,
            "entry_authorization_enabled": reconciliation[0] if reconciliation else None,
        }

    @app.get("/api/v1/events")
    def events():
        return Response(": db gate\n\n", media_type="text/event-stream")

    @app.get("/api/v1/{path:path}")
    def ancillary_api(path: str):
        if path == "ping":
            return {"ok": True}
        if path == "strategies":
            return {"strategies": []}
        return JSONResponse({})

    return app


def main() -> int:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18766
    admin = None
    try:
        admin, admin_dsn, manager_dsn, accounting_dsn, repair_id = _start_database()
        app = _build_app(admin, admin_dsn, manager_dsn, accounting_dsn, repair_id)
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"),
        )

        def stop(_signum, _frame):
            server.should_exit = True

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        server.run()
        return 0
    finally:
        identity_router.set_identity_repair_transport_for_tests(None)
        accounting_router.set_accounting_service_for_tests(None)
        manager_module._redis_revoke = None
        manager_module._revoke_degraded_since = None
        manager_module._revoke_healthy_since = None
        manager_module._revoke_degraded_alerted = False
        if admin is not None:
            try:
                with admin.cursor() as cursor:
                    cursor.execute(
                        "ALTER ROLE identity_repair_manager NOLOGIN PASSWORD NULL",
                    )
                    cursor.execute(
                        "ALTER ROLE accounting_manager NOLOGIN PASSWORD NULL",
                    )
            except Exception:
                pass
            admin.close()
        _cleanup_container()


if __name__ == "__main__":
    raise SystemExit(main())
