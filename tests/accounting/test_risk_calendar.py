"""Deployment-local IANA risk-calendar and protected persistence contracts."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from decimal import Decimal
import os
from pathlib import Path
import re
import subprocess

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from tests.accounting.test_012_accounting_journal import accounting_journal_pg  # noqa: F401


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("zone", "risk_date", "start", "end", "hours"),
    (
        ("UTC", date(2026, 10, 28), "2026-10-28T00:00:00+00:00", "2026-10-29T00:00:00+00:00", 24),
        ("Asia/Dubai", date(2026, 10, 28), "2026-10-27T20:00:00+00:00", "2026-10-28T20:00:00+00:00", 24),
        ("America/New_York", date(2026, 3, 8), "2026-03-08T05:00:00+00:00", "2026-03-09T04:00:00+00:00", 23),
        ("America/New_York", date(2026, 11, 1), "2026-11-01T04:00:00+00:00", "2026-11-02T05:00:00+00:00", 25),
    ),
)
def test_local_midnight_window_uses_iana_dst_rules(zone, risk_date, start, end, hours):
    from nui.sdk.risk_calendar import risk_day_window

    window = risk_day_window(risk_date, zone)
    assert window.risk_date == risk_date
    assert window.timezone_name == zone
    assert window.start_utc.isoformat() == start
    assert window.end_utc.isoformat() == end
    assert (window.end_utc - window.start_utc).total_seconds() == hours * 3600
    with pytest.raises((AttributeError, TypeError)):
        window.timezone_name = "UTC"


def test_instant_maps_to_local_risk_date_and_rejects_naive_or_non_iana_values():
    from nui.sdk.risk_calendar import risk_day_for_instant, validate_iana_timezone

    assert risk_day_for_instant(
        datetime(2026, 10, 27, 21, tzinfo=timezone.utc), "Asia/Dubai"
    ).risk_date == date(2026, 10, 28)
    for invalid in ("", "UTC+04:00", "+04:00", "Not/AZone", " Asia/Dubai"):
        with pytest.raises(ValueError):
            validate_iana_timezone(invalid)
    with pytest.raises(ValueError, match="timezone-aware"):
        risk_day_for_instant(datetime(2026, 10, 28), "UTC")


def test_journal_day_baseline_is_derived_from_epoch_opening_and_prior_events():
    from nui.sdk.risk_calendar import journal_baseline_amount, risk_day_window

    class Event:
        def __init__(self, amount: str, event_time_ms: int, event_type="FUNDING"):
            self.amount = Decimal(amount)
            self.event_time_ms = event_time_ms
            self.event_type = event_type

    window = risk_day_window(date(2026, 10, 28), "Asia/Dubai")
    assert journal_baseline_amount(
        Decimal("100"),
        (
            Event(
                "100", int(datetime(2026, 10, 27, 18, tzinfo=timezone.utc).timestamp() * 1000),
                "OPENING_ALLOCATION",
            ),
            Event("2.5", int(datetime(2026, 10, 27, 19, tzinfo=timezone.utc).timestamp() * 1000)),
            Event("7", int(window.start_utc.timestamp() * 1000)),
        ),
        window,
    ) == Decimal("102.5")


def test_settings_loads_validated_immutable_risk_timezone_and_fails_safe(monkeypatch):
    from nui.sdk.settings import Settings

    monkeypatch.delenv("RISK_TIMEZONE", raising=False)
    assert Settings.from_env().risk_timezone == "UTC"
    monkeypatch.setenv("RISK_TIMEZONE", "Asia/Dubai")
    settings = Settings.from_env()
    assert settings.risk_timezone == "Asia/Dubai"
    with pytest.raises(ValidationError):
        Settings(risk_timezone="UTC+04:00")
    with pytest.raises(ValidationError):
        settings.risk_timezone = "UTC"


def test_setup_questionnaire_is_single_detection_path_and_preflight_fails_missing_invalid():
    setup = (ROOT / "scripts/init-secrets.sh").read_text()
    preflight = (ROOT / "scripts/preflight.sh").read_text()
    example = (ROOT / ".env.example").read_text()
    compose = (ROOT / "docker-compose.yml").read_text()
    assert "RISK_TIMEZONE=UTC" in example
    assert "detect_server_iana_timezone" in setup
    for branch in ("linux", "darwin", "microsoft", "wsl"):
        assert branch in setup.lower()
    assert "--detect-risk-timezone" in setup
    assert "RISK_TIMEZONE" in preflight
    assert "--detect-risk-timezone" in preflight
    assert "required" in preflight.lower()
    assert "invalid iana" in preflight.lower()
    assert "differs from server timezone" in preflight.lower()
    assert 'RISK_TIMEZONE:             "${RISK_TIMEZONE-}"' in compose


def _mock_command(directory: Path, name: str, body: str) -> None:
    command = directory / name
    command.write_text(f"#!/bin/sh\n{body}\n")
    command.chmod(0o755)


def test_macos_zoneinfo_symlink_prefix_is_detected_as_exact_iana(tmp_path):
    commands = tmp_path / "bin"
    commands.mkdir()
    _mock_command(commands, "uname", "printf 'Darwin\\n'")
    _mock_command(
        commands, "readlink",
        "printf '/var/db/timezone/zoneinfo/Asia/Dubai\\n'",
    )
    result = subprocess.run(
        [str(ROOT / "scripts/init-secrets.sh"), "--detect-risk-timezone"],
        text=True, capture_output=True, check=False,
        env={**os.environ, "PATH": f"{commands}:{os.environ['PATH']}"},
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "Asia/Dubai"


@pytest.mark.parametrize("platform", ("Linux", "Darwin"))
def test_existing_risk_timezone_key_update_is_portable(tmp_path, platform):
    commands = tmp_path / "bin"
    commands.mkdir()
    _mock_command(commands, "uname", f"printf '{platform}\\n'")
    _mock_command(commands, "sed", "exit 91")
    env_file = tmp_path / ".env"
    env_file.write_text("OTHER=value\nRISK_TIMEZONE=UTC\nLAST=value\n")
    result = subprocess.run(
        [
            str(ROOT / "scripts/init-secrets.sh"), "--update-env-key",
            str(env_file), "RISK_TIMEZONE", "America/New_York",
        ],
        text=True, capture_output=True, check=False,
        env={**os.environ, "PATH": f"{commands}:{os.environ['PATH']}"},
    )
    assert result.returncode == 0, result.stderr
    assert env_file.read_text() == (
        "OTHER=value\nRISK_TIMEZONE=America/New_York\nLAST=value\n"
    )


def test_generic_admin_metadata_writer_rejects_protected_accounting_prefix_before_db():
    from nui.manager.routers.admin import set_nui_metadata

    for key in ("accounting.risk_timezone", "accounting.reset", "Accounting.foo"):
        with pytest.raises(HTTPException) as exc:
            set_nui_metadata(key, {"value": "UTC"}, _={"sub": "admin"}, _csrf=None)
        assert exc.value.status_code == 403


def test_typed_accounting_timezone_api_validates_and_uses_narrow_service(monkeypatch):
    from nui.manager.routers import accounting

    calls = []

    class Service:
        def configure_risk_timezone(self, **kwargs):
            calls.append(kwargs)
            return {
                "risk_timezone": kwargs["risk_timezone"],
                "previous_risk_timezone": "UTC",
                "changed": True,
                "warning": None,
            }

    accounting.set_accounting_service_for_tests(Service())
    monkeypatch.setenv("NUI_RECOVERY_ADMINS", "approved-admin")
    try:
        response = accounting.set_risk_timezone(
            accounting.RiskTimezoneBody(risk_timezone="Asia/Dubai"),
            _auth={"sub": "approved-admin"}, _csrf=None,
        )
        assert response.risk_timezone == "Asia/Dubai"
        assert calls == [{"risk_timezone": "Asia/Dubai", "actor": "approved-admin"}]
        with pytest.raises(ValidationError):
            accounting.RiskTimezoneBody(risk_timezone="UTC+04:00")
        route = next(
            route for route in accounting.router.routes
            if route.path == "/api/v1/accounting/risk-timezone"
        )
        dependencies = {dependency.call for dependency in route.dependant.dependencies}
        assert accounting._require_authed_local in dependencies
        assert accounting.require_csrf_token in dependencies
        assert route.response_model is accounting.RiskTimezoneResponse
    finally:
        accounting.set_accounting_service_for_tests(None)


def test_reset_preview_and_activation_bind_the_validated_timezone(monkeypatch):
    from tests.accounting.test_accounting_reset_api import (
        FakeTransport, POOL_ID, _allocation_config, _reset_execution, _service,
    )
    from nui.sdk.settings import reset_settings_cache_for_tests
    from uuid import UUID

    monkeypatch.setenv("RISK_TIMEZONE", "Asia/Dubai")
    reset_settings_cache_for_tests()
    transport = FakeTransport()
    service = _service(transport)
    preview = service.preview_reset(
        pool_id=POOL_ID, actor="admin", reason="calendar-bound reset",
        **_allocation_config(),
    )
    assert preview["risk_timezone"] == "Asia/Dubai"
    service.execute_reset(
        pool_id=POOL_ID,
        actor="admin",
        request=_reset_execution(
            reason="calendar-bound reset",
            preview_id=UUID(preview["preview_id"]),
            preview_token=preview["preview_token"],
            payload_hash=preview["payload_hash"],
            source_hash=preview["source_hash"],
        ),
    )
    activation = next(
        value for name, value in transport.calls if name == "activate_fixed_reset"
    )
    assert activation["risk_timezone"] == "Asia/Dubai"


def test_migration_exposes_only_typed_manager_timezone_mutation_and_immutable_binding():
    migration = re.sub(
        r"\s+", " ",
        (ROOT / "alembic/versions/012_accounting_journal.py").read_text(),
    ).lower()
    grants = re.sub(
        r"\s+", " ",
        (ROOT / "scripts/role-separation-grants.sql").read_text(),
    ).lower()
    assert "function public.set_accounting_risk_timezone" in migration
    assert "security definer set search_path = pg_catalog, public, pg_temp" in migration
    assert "to accounting_reset_intent" in migration
    assert "set_accounting_metadata(text,text,timestamptz) to accounting_reset_intent" not in migration
    assert "new.risk_timezone is distinct from old.risk_timezone" in migration
    assert "accounting_reset_previewed" in migration
    assert "audit.payload::jsonb" in migration
    assert "pg_advisory_xact_lock" in migration
    assert "initialize_only" in migration
    assert "coalesce(new.risk_timezone, 'utc')" not in migration
    assert "metadata is required before accounting epoch bootstrap" in migration
    assert "p_risk_timezone text" in migration
    assert re.search(
        r"insert into public\.accounting_epochs .*?risk_timezone.*? values",
        migration,
    )
    assert "set_accounting_risk_timezone" in grants
    assert (
        "initialize_accounting_risk_timezone(text) to accounting_coordinator"
        in grants
    )
    assert "set_accounting_metadata(text,text,timestamptz) to accounting_ingest" not in migration


def test_coordinator_persists_metadata_and_daily_baseline_while_relay_imports_shared_calendar():
    repository = (ROOT / "ops/accounting-coordinator/repository.py").read_text()
    coordinator = (ROOT / "ops/accounting-coordinator/main.py").read_text()
    relay = (ROOT / "ops/telegram-relay/queries.py").read_text()
    assert "from nui.sdk.risk_calendar import" in coordinator
    assert "SELECT risk_timezone FROM public.accounting_epochs" in repository
    assert "FROM public.metadata" not in repository
    assert "def record_daily_baseline" in repository
    assert "record_daily_baseline(" in coordinator
    assert "journal_baseline_amount(" in coordinator
    assert "from nui.sdk.risk_calendar import" in relay


def test_live_typed_timezone_capability_trigger_and_role_boundaries(accounting_journal_pg):  # noqa: F811
    _, connection = accounting_journal_pg
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT has_function_privilege('accounting_manager', "
            "'public.set_accounting_risk_timezone(text,text,jsonb)','EXECUTE'), "
            "has_function_privilege('accounting_manager', "
            "'public.set_accounting_metadata(text,text,timestamp with time zone)','EXECUTE')"
        )
        assert cursor.fetchone() == (True, False)
        cursor.execute(
            "SELECT has_function_privilege('accounting_coordinator', "
            "'public.initialize_accounting_risk_timezone(text)','EXECUTE'), "
            "has_function_privilege('accounting_coordinator', "
            "'public.set_accounting_risk_timezone(text,text,jsonb)','EXECUTE'), "
            "has_function_privilege('accounting_coordinator', "
            "'public.set_accounting_metadata(text,text,timestamp with time zone)',"
            "'EXECUTE'), has_function_privilege('accounting_ingest', "
            "'public.set_accounting_metadata(text,text,timestamp with time zone)',"
            "'EXECUTE')"
        )
        assert cursor.fetchone() == (True, False, False, False)
        cursor.execute("SET ROLE accounting_coordinator")
        with pytest.raises(Exception, match="valid IANA"):
            cursor.execute(
                "SELECT public.initialize_accounting_risk_timezone('Invalid/Timezone')"
            )
        with pytest.raises(Exception, match="permission denied"):
            cursor.execute(
                "SELECT public.set_accounting_metadata("
                "'accounting.risk_timezone','UTC',clock_timestamp())"
            )
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE accounting_manager")
        cursor.execute(
            "SELECT public.set_accounting_risk_timezone(%s,%s,%s::jsonb)",
            ("America/New_York", "calendar-test", '{"risk_timezone":"America/New_York"}'),
        )
        result = cursor.fetchone()[0]
        assert result["risk_timezone"] == "America/New_York"
        for statement in (
            "INSERT INTO metadata(strategy_id,key,value,updated_at) "
            "VALUES ('__system__','accounting.direct','UTC',clock_timestamp())",
            "UPDATE metadata SET value='UTC' "
            "WHERE strategy_id='__system__' AND key='accounting.risk_timezone'",
            "DELETE FROM metadata WHERE strategy_id='__system__' "
            "AND key='accounting.risk_timezone'",
            "SELECT public.set_accounting_metadata("
            "'accounting.risk_timezone','UTC',clock_timestamp())",
        ):
            with pytest.raises(Exception):
                cursor.execute(statement)
        cursor.execute("RESET ROLE")
        cursor.execute("SET ROLE strategy_user")
        for statement in (
            "INSERT INTO metadata(strategy_id,key,value,updated_at) "
            "VALUES ('__system__','accounting.strategy','UTC',clock_timestamp())",
            "UPDATE metadata SET value='UTC' "
            "WHERE strategy_id='__system__' AND key='accounting.risk_timezone'",
            "DELETE FROM metadata WHERE strategy_id='__system__' "
            "AND key='accounting.risk_timezone'",
        ):
            with pytest.raises(Exception):
                cursor.execute(statement)
        cursor.execute("RESET ROLE")
        cursor.execute(
            "INSERT INTO accounting_pools "
            "(pool_key,venue,account_fingerprint,pool_kind,asset,account_mode,eligibility_state) "
            "VALUES ('calendar-test','BINANCE','calendar-account','FUTURES','USDT',"
            "'SINGLE_ASSET','RECONSTRUCTING') RETURNING id"
        )
        pool_id = cursor.fetchone()[0]
        cursor.execute(
            "INSERT INTO accounting_epochs "
            "(pool_id,state,is_reconstructed,reconstruction_method,cutoff_at,risk_timezone,actor,reason) "
            "VALUES (%s,'RECONSTRUCTING',TRUE,'VENUE_INCOME_REPLAY',clock_timestamp(),"
            "'America/New_York','calendar-test','calendar trigger') RETURNING id",
            (pool_id,),
        )
        epoch_id = cursor.fetchone()[0]
        with pytest.raises(Exception, match="immutable"):
            cursor.execute(
                "UPDATE accounting_epochs SET risk_timezone='UTC' WHERE id=%s",
                (epoch_id,),
            )


@pytest.mark.parametrize("configured_timezone", ("Asia/Dubai", "UTC"))
def test_live_fresh_coordinator_startup_persists_timezone_before_pool_and_epoch(
    accounting_journal_pg, configured_timezone,  # noqa: F811
):
    from tests.accounting import test_observation_coordinator as coordinator_tests

    _, connection = accounting_journal_pg
    repo = coordinator_tests.repository.AccountingRepository(
        connection, revision="calendar-startup",
    )
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE accounting_coordinator")
    assert repo.try_acquire_leader(f"fresh-{configured_timezone}") is True
    binding = repo.initialize_risk_timezone(configured_timezone)
    assert binding["risk_timezone"] == configured_timezone
    pool_id = repo.ensure_pool(
        pool_key=f"fresh-{configured_timezone}", account_namespace="acct",
        observation=coordinator_tests._account(), account_uid=123456789,
    )
    epoch = repo.ensure_approved_epoch(pool_id)
    assert epoch.risk_timezone == configured_timezone
    with connection.cursor() as cursor:
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT value FROM metadata WHERE strategy_id='__system__' "
            "AND key='accounting.risk_timezone'"
        )
        assert cursor.fetchone()[0] == configured_timezone
        cursor.execute(
            "SELECT count(*) FROM accounting_pools WHERE id=%s", (pool_id,)
        )
        assert cursor.fetchone()[0] == 1


def test_live_missing_metadata_refuses_direct_epoch_bootstrap(accounting_journal_pg):  # noqa: F811
    from tests.accounting import test_observation_coordinator as coordinator_tests

    _, connection = accounting_journal_pg
    repo = coordinator_tests.repository.AccountingRepository(
        connection, revision="calendar-missing",
    )
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE accounting_coordinator")
    pool_id = repo.ensure_pool(
        pool_key="missing-calendar", account_namespace="acct",
        observation=coordinator_tests._account(), account_uid=123456789,
    )
    with pytest.raises(Exception, match="metadata is required"):
        repo.ensure_approved_epoch(pool_id)
    with connection.cursor() as cursor:
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT count(*) FROM accounting_epochs WHERE pool_id=%s", (pool_id,)
        )
        assert cursor.fetchone()[0] == 0


def test_live_startup_mismatch_warns_without_mutation_and_dual_race_is_idempotent(
    accounting_journal_pg,  # noqa: F811
):
    import psycopg2
    from tests.accounting import test_observation_coordinator as coordinator_tests

    _, connection = accounting_journal_pg
    params = connection.get_dsn_parameters()

    def initialize(label):
        worker = psycopg2.connect(
            host=params["host"], port=params["port"], dbname=params["dbname"],
            user=params["user"], password="accounting-schema-gate",
        )
        try:
            with worker.cursor() as cursor:
                cursor.execute("SET ROLE accounting_coordinator")
            repo = coordinator_tests.repository.AccountingRepository(
                worker, revision=label,
            )
            return repo.initialize_risk_timezone("Asia/Dubai")
        finally:
            worker.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        bindings = list(executor.map(initialize, ("futures", "spot")))
    assert [item["risk_timezone"] for item in bindings] == [
        "Asia/Dubai", "Asia/Dubai",
    ]
    repo = coordinator_tests.repository.AccountingRepository(
        connection, revision="mismatch",
    )
    with connection.cursor() as cursor:
        cursor.execute("SET ROLE accounting_coordinator")
    mismatch = repo.initialize_risk_timezone("UTC")
    assert mismatch["risk_timezone"] == "Asia/Dubai"
    assert mismatch["changed"] is False
    assert "differs" in mismatch["warning"]
    with connection.cursor() as cursor:
        cursor.execute("RESET ROLE")
        cursor.execute(
            "SELECT value, count(*) OVER () FROM metadata "
            "WHERE strategy_id='__system__' AND key='accounting.risk_timezone'"
        )
        assert cursor.fetchone() == ("Asia/Dubai", 1)
        cursor.execute(
            "SELECT count(*), bool_and(row_hash IS NOT NULL), "
            "bool_and(prev_hash IS NOT NULL) FROM nui_audit_log "
            "WHERE action='accounting_risk_timezone_initialized'"
        )
        assert cursor.fetchone() == (3, True, True)
