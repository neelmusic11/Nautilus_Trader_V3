"""Disposable PostgreSQL-backed manager/UI release-gate fixture.

This test-only server boots a uniquely named fresh-initdb container, records one
candidate through the production observation function, and serves the checked-in
manager UI against the real restricted manager transport.  It never connects to
or mutates a deployed database.
"""

from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import types
import uuid


ROOT = Path(__file__).resolve().parents[2]
INIT_DIR = ROOT / "postgres" / "init"
CONTAINER = f"nt-ir-manager-ui-{os.getpid()}-{uuid.uuid4().hex[:8]}"
POSTGRES_PASSWORD = "identity-repair-manager-ui-gate"
MANAGER_PASSWORD = "identity-repair-manager-role-gate"
DB_NAME = "nt_trading"
DB_USER = "nt_trading_ops"
IMAGE = os.environ.get("NT_V3_PG_IMAGE", "nt-v3-postgres:16-pgbr")
FIXTURE_TOKEN = os.environ.get("IR_UI_FIXTURE_TOKEN", "")
if not FIXTURE_TOKEN or FIXTURE_TOKEN.strip() != FIXTURE_TOKEN:
    raise RuntimeError("IR_UI_FIXTURE_TOKEN must be a nonempty exact string")

os.environ.setdefault("NAUTILUS_UI_PASSWORD", "db-gate-password")
os.environ.setdefault("NAUTILUS_UI_SECRET", "identity-repair-db-ui-gate-secret")
sys.path.insert(0, str(ROOT))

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

from nui.manager.identity_repair import IdentityRepairManagerTransport  # noqa: E402
from nui.manager.routers.auth import router as auth_router  # noqa: E402
from nui.manager.routers import identity_repairs as identity_router  # noqa: E402
from nui.manager.ui_assets import _get_dashboard_html  # noqa: E402
from nui.sdk.identity_repair_observation import (  # noqa: E402
    record_identity_repair_observation,
)
from tests.test_reconciliation_identity_repair_pg import (  # noqa: E402
    _fresh_observation_request,
    _insert_live_trade,
)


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
    admin = psycopg2.connect(admin_dsn, connect_timeout=10)
    admin.autocommit = True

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

    manager_dsn = (
        "postgresql://identity_repair_manager:"
        f"{MANAGER_PASSWORD}@127.0.0.1:{port}/{DB_NAME}"
    )
    return admin, manager_dsn, result["repair_id"]


def _build_app(admin, manager_dsn: str, repair_id: int) -> FastAPI:
    transport = IdentityRepairManagerTransport(dsn_loader=lambda: manager_dsn)
    identity_router.set_identity_repair_transport_for_tests(transport)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount(
        "/static",
        StaticFiles(directory=str(ROOT / "nui" / "manager" / "static")),
        name="static",
    )
    app.include_router(auth_router)
    app.include_router(identity_router.router)

    @app.get("/__fixture/identity")
    def fixture_identity():
        return {"fixture_token": FIXTURE_TOKEN}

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
        return {
            "manager_role": manager_role,
            "direct_repair_table_select": direct_table_select,
            "auto_enqueue_enabled": auto_enqueue,
            "command_count": command_count,
            "command_status": status,
            "command_lifecycle": lifecycle,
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
        admin, manager_dsn, repair_id = _start_database()
        app = _build_app(admin, manager_dsn, repair_id)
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
        if admin is not None:
            try:
                with admin.cursor() as cursor:
                    cursor.execute(
                        "ALTER ROLE identity_repair_manager NOLOGIN PASSWORD NULL",
                    )
            except Exception:
                pass
            admin.close()
        _cleanup_container()


if __name__ == "__main__":
    raise SystemExit(main())
