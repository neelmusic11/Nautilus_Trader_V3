"""Behavioural gate for the updater's one-shot startup low-cadence catch-up.

Bug context (2026-07-12): the binance-data-updater container was restarted at
06:00 UTC. The main refresh loop sleeps to the top of the next hour (07:00) on
startup, so the 06:30 6h-candle fire was skipped; because 6h candles only fire
at 00:30/06:30/12:30/18:30 the 6h marketdata stayed frozen at the 18:00 bar and
the health monitor fired hourly CRITICAL "PG marketdata stale" Telegram alerts
until the next fire at 12:30.

The fix adds a one-shot catch-up at startup that re-fetches the low-cadence
sources (6h / 1d / funding) *before* the main loop, so a restart never opens a
multi-hour gap. These tests DRIVE the actual shell script (not a substring grep)
with a stubbed `python3` on PATH that records each invocation, and assert:

  1. all three low-cadence fetches fire on startup, and
  2. the catch-up is non-fatal — a failing fetch does not abort the remaining
     fetches or crash the script (which would Docker-restart-loop the updater).
"""

import importlib.util
import os
import shlex
import stat
import subprocess
import sys
import time
import types
from pathlib import Path
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
REFRESH_LOOP = (
    REPO_ROOT / "ops" / "binance-data-updater" / "scripts" / "binance_data_refresh_loop.sh"
)
PG_READY_PROBE = (
    REPO_ROOT / "ops" / "binance-data-updater" / "scripts" / "startup_pg_ready_probe.py"
)
DATA_UPDATER_SCRIPTS = PG_READY_PROBE.parent


def _write_stub_python3(
    bin_dir: Path,
    argv_log: Path,
    fail_match: str = "",
    *,
    fail_sleep_seconds: int = 0,
) -> None:
    """Create a fake `python3` that logs its argv and exits 0 (or 1 if its
    argv contains `fail_match`, to simulate a transient fetch failure)."""
    stub = bin_dir / "python3"
    stub.write_text(
        "#!/usr/bin/bash\n"
        f'echo "$@" >> {shlex.quote(str(argv_log))}\n'
        + (
            f'case "$*" in *{shlex.quote(fail_match)}*) '
            f"sleep {fail_sleep_seconds}; exit 1 ;; esac\n"
            if fail_match
            else ""
        )
        + "exit 0\n"
    )
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def _run_startup(
    tmp_path: Path,
    fail_match: str = "",
    *,
    readiness_timeout_seconds: str | None = None,
    connect_timeout_seconds: str | None = None,
    fail_sleep_seconds: int = 0,
    process_timeout_seconds: int = 60,
) -> tuple[int, list[str], bool]:
    bin_dir = tmp_path / "bin"
    if os.pathsep in str(bin_dir):
        raise ValueError("temporary bin must be a single PATH entry")
    bin_dir.mkdir()
    for name in ("bash", "date", "mkdir", "sleep", "timeout"):
        (bin_dir / name).symlink_to(Path("/usr/bin") / name)
    argv_log = tmp_path / "argv.log"
    argv_log.write_text("")
    _write_stub_python3(
        bin_dir,
        argv_log,
        fail_match=fail_match,
        fail_sleep_seconds=fail_sleep_seconds,
    )

    # Marker-file test seam: the script exits after the startup path only when
    # this file exists AND is non-empty, so a stray env var alone can never
    # trigger the early exit in production.
    marker = tmp_path / "catchup_only.marker"
    marker.write_text("1")

    # Keep the reviewed loop byte-for-byte except for its two container paths.
    source = REFRESH_LOOP.read_bytes()
    for line, path, local in (
        (b'LOG_DIR="/app/logs"', b"/app/logs", b"./logs"),
        (b'  local secret_file="/run/secrets/${secret_name}"', b"/run/secrets", b"./secrets"),
    ):
        if source.count(path) != 1 or line not in source.splitlines():
            raise ValueError(f"unexpected updater path: {path!r}")
        source = source.replace(path, local)
    script = tmp_path / REFRESH_LOOP.name
    script.write_bytes(source)

    health_file = tmp_path / "data_updater_health"
    env = {
        "PATH": str(bin_dir),
        "DOCKER_HOST": "unix:///dev/null",
        "DBV3_STARTUP_CATCHUP_ONLY_MARKER": str(marker),
        "DBV3_DATA_UPDATER_HEALTH_FILE": str(health_file),
    }
    if readiness_timeout_seconds is not None:
        env["DBV3_STARTUP_PG_READY_TIMEOUT_SECONDS"] = readiness_timeout_seconds
    if connect_timeout_seconds is not None:
        env["DBV3_STARTUP_PG_CONNECT_TIMEOUT_SECONDS"] = connect_timeout_seconds

    proc = subprocess.run(
        [str(bin_dir / "bash"), str(script)],
        env=env,
        capture_output=True,
        text=True,
        timeout=process_timeout_seconds,
        cwd=tmp_path,
    )
    lines = [ln for ln in argv_log.read_text().splitlines() if ln.strip()]
    return proc.returncode, lines, health_file.exists()


def test_startup_fixture_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/untrusted")
    monkeypatch.setenv("BASH_ENV", "/untrusted/profile")
    monkeypatch.setenv("DBV3_STARTUP_PG_READY_TIMEOUT_SECONDS", "0")
    with patch.object(subprocess, "run") as run:
        _run_startup(tmp_path)

    command = run.call_args.args[0]
    options = run.call_args.kwargs
    bin_dir = tmp_path / "bin"
    assert options["env"] == {
        "PATH": str(bin_dir),
        "DOCKER_HOST": "unix:///dev/null",
        "DBV3_STARTUP_CATCHUP_ONLY_MARKER": str(tmp_path / "catchup_only.marker"),
        "DBV3_DATA_UPDATER_HEALTH_FILE": str(tmp_path / "data_updater_health"),
    }
    tools = {"bash", "date", "mkdir", "sleep", "timeout"}
    assert {p.name for p in bin_dir.iterdir()} == tools | {"python3"}
    for name in tools:
        assert (bin_dir / name).readlink() == Path("/usr/bin") / name
    assert not (bin_dir / "python3").is_symlink()
    assert Path(options["cwd"]) == tmp_path
    script = Path(command[-1])
    assert script.parent == tmp_path
    assert script.read_bytes() == (
        REFRESH_LOOP.read_bytes()
        .replace(b"/app/logs", b"./logs")
        .replace(b"/run/secrets", b"./secrets")
    )


def test_startup_fixture_isolation_rejects_path_separator(tmp_path):
    unsafe = tmp_path / "unsafe:bin"
    unsafe.mkdir()
    with patch.object(subprocess, "run") as run, pytest.raises(ValueError, match="PATH"):
        _run_startup(unsafe)
    run.assert_not_called()


@pytest.mark.parametrize("path", ["/app/logs", "/run/secrets"])
def test_startup_fixture_isolation_rejects_duplicate_paths(tmp_path, path):
    changed = tmp_path / "changed.sh"
    changed.write_text(REFRESH_LOOP.read_text() + f'\necho "{path}"\n')
    with patch.object(sys.modules[__name__], "REFRESH_LOOP", changed), patch.object(
        subprocess, "run"
    ) as run:
        with pytest.raises(ValueError, match="unexpected updater path"):
            _run_startup(tmp_path)
    run.assert_not_called()


def test_startup_catchup_fetches_low_cadence_sources(tmp_path):
    rc, argv_lines, _health_exists = _run_startup(tmp_path)

    assert rc == 0, "startup path must exit cleanly in catch-up-only test mode"

    joined = "\n".join(argv_lines)
    # The three low-cadence fetches a restart can skip for hours must all fire.
    # The candle fetches MUST pass --catchup so the 10-min post-boundary settle
    # grace is dropped — otherwise a restart within 10 min of a boundary (the
    # 06:00 incident) no-ops and re-opens the gap. See _candles_up_to_date.
    assert any("candles" in a and "-t 6h" in a and "--catchup" in a for a in argv_lines), (
        f"6h catch-up fetch not invoked with --catchup; saw:\n{joined}"
    )
    assert any("candles" in a and "-t 1d" in a and "--catchup" in a for a in argv_lines), (
        f"1d catch-up fetch not invoked with --catchup; saw:\n{joined}"
    )
    # Funding must fire, and must NOT carry --catchup (the funding subparser
    # rejects it; cmd_funding's own grace handles the skipped-fire case).
    assert any("funding" in a and "--catchup" not in a for a in argv_lines), (
        f"funding catch-up fetch not invoked, or wrongly passed --catchup; saw:\n{joined}"
    )


def test_startup_catchup_is_non_fatal_and_continues_after_failure(tmp_path):
    # Simulate the 6h fetch failing at boot (transient Binance blip). The script
    # must NOT exit non-zero (that would crash-loop the container under Docker's
    # restart policy) and must still attempt the remaining low-cadence fetches.
    rc, argv_lines, _health_exists = _run_startup(tmp_path, fail_match="-t 6h")

    assert rc == 0, "a failed catch-up fetch must not crash the updater"

    joined = "\n".join(argv_lines)
    assert any("-t 6h" in a for a in argv_lines), "6h fetch should have been attempted"
    assert any("-t 1d" in a for a in argv_lines), (
        f"1d fetch must still run after 6h failure; saw:\n{joined}"
    )
    assert any("funding" in a for a in argv_lines), (
        f"funding fetch must still run after 6h failure; saw:\n{joined}"
    )


def test_startup_exits_before_health_or_catchup_when_pg_readiness_never_succeeds(tmp_path):
    rc, argv_lines, health_exists = _run_startup(
        tmp_path,
        fail_match="startup_pg_ready_probe.py",
        readiness_timeout_seconds="0",
    )

    joined = "\n".join(argv_lines)
    assert rc != 0, "permanent canonical PostgreSQL readiness failure must fail startup"
    assert not argv_lines, f"zero-second readiness timeout must not start a probe; saw:\n{joined}"
    assert not health_exists, "health stamp must not be written before PG readiness succeeds"
    assert not any("initial_historical_backfill.py" in a for a in argv_lines), (
        f"initial backfill must not run before PG readiness; saw:\n{joined}"
    )
    assert not any("fetch_data.py" in a for a in argv_lines), (
        f"startup catch-up must not run before PG readiness; saw:\n{joined}"
    )


@pytest.mark.parametrize("connect_timeout_seconds", ["0", "999999"])
def test_startup_readiness_deadline_bounds_zero_and_huge_connect_timeout(
    tmp_path, connect_timeout_seconds
):
    started = time.monotonic()

    rc, argv_lines, health_exists = _run_startup(
        tmp_path,
        fail_match="startup_pg_ready_probe.py",
        readiness_timeout_seconds="1",
        connect_timeout_seconds=connect_timeout_seconds,
        fail_sleep_seconds=5,
        process_timeout_seconds=3,
    )

    elapsed = time.monotonic() - started
    joined = "\n".join(argv_lines)
    assert rc != 0, "failed canonical PostgreSQL readiness must fail startup"
    assert elapsed < 3, (
        "outer readiness deadline must bound a wedged probe even when "
        f"DBV3_STARTUP_PG_CONNECT_TIMEOUT_SECONDS={connect_timeout_seconds}"
    )
    assert any("startup_pg_ready_probe.py" in a for a in argv_lines), (
        f"readiness probe should have been attempted; saw:\n{joined}"
    )
    assert not health_exists, "health stamp must not be written before PG readiness succeeds"
    assert not any("initial_historical_backfill.py" in a for a in argv_lines), (
        f"initial backfill must not run before PG readiness; saw:\n{joined}"
    )
    assert not any("fetch_data.py" in a for a in argv_lines), (
        f"startup catch-up must not run before PG readiness; saw:\n{joined}"
    )


def test_startup_pg_ready_probe_uses_bounded_positive_connect_timeout(monkeypatch):
    captured_timeouts: list[int] = []

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def execute(self, _sql, _params=None):
            return None

        def fetchone(self):
            return (1,)

        def fetchall(self):
            return []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def cursor(self):
            return FakeCursor()

    fake_psycopg2 = types.SimpleNamespace(
        connect=lambda _dsn, *, connect_timeout: captured_timeouts.append(
            connect_timeout
        )
        or FakeConnection()
    )
    fake_marketdata_dsn = types.SimpleNamespace(
        read_marketdata_dsn=lambda: ("postgresql://example", "canonical:marketdata")
    )
    monkeypatch.setitem(sys.modules, "psycopg2", fake_psycopg2)
    monkeypatch.setitem(sys.modules, "marketdata_dsn", fake_marketdata_dsn)

    spec = importlib.util.spec_from_file_location("startup_pg_ready_probe", PG_READY_PROBE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    monkeypatch.setenv("DBV3_STARTUP_PG_CONNECT_TIMEOUT_SECONDS", "0")
    assert module.main() == 0
    monkeypatch.setenv("DBV3_STARTUP_PG_CONNECT_TIMEOUT_SECONDS", "999999")
    assert module.main() == 0

    assert captured_timeouts == [1, 5]


def test_startup_pg_ready_probe_fails_when_pg_sync_write_privileges_missing(monkeypatch, tmp_path):
    executed_sql: list[str] = []

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def execute(self, sql, params=None):
            executed_sql.append(sql)
            executed_sql.extend(params or ())

        def fetchall(self):
            return [("candles", "INSERT", "missing table privilege")]

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def cursor(self):
            return FakeCursor()

    fake_psycopg2 = types.SimpleNamespace(
        connect=lambda _dsn, *, connect_timeout: FakeConnection()
    )
    module = _load_startup_probe(monkeypatch, fake_psycopg2, tmp_path)

    monkeypatch.setenv("ALLOW_PG_DSN_ENV", "1")
    monkeypatch.setenv("PG_MARKETDATA_DSN", "postgresql://direct-marketdata")

    assert module.main() == 1
    joined_sql = "\n".join(executed_sql)
    assert "has_table_privilege" in joined_sql
    assert "candles" in joined_sql
    assert "candles_5m" in joined_sql
    assert "funding_rates" in joined_sql
    assert "market_caps" in joined_sql
    assert "instruments" in joined_sql
    assert "initial_backfill_log" in joined_sql
    assert "SELECT 1" not in joined_sql


def test_startup_pg_ready_probe_proves_unqualified_writes_resolve_to_public(monkeypatch, tmp_path):
    executed: list[tuple[str, object]] = []

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def execute(self, sql, params=None):
            executed.append((sql, params))

        def fetchall(self):
            return [("candles", "INSERT", "unqualified relation does not resolve to public")]

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def cursor(self):
            return FakeCursor()

    fake_psycopg2 = types.SimpleNamespace(
        connect=lambda _dsn, *, connect_timeout: FakeConnection()
    )
    module = _load_startup_probe(monkeypatch, fake_psycopg2, tmp_path)

    monkeypatch.setenv("ALLOW_PG_DSN_ENV", "1")
    monkeypatch.setenv("PG_MARKETDATA_DSN", "postgresql://direct-marketdata")

    assert module.main() == 1
    assert len(executed) == 1
    sql, params = executed[0]
    assert "has_schema_privilege('public', 'USAGE')" in sql
    assert "to_regclass(format('%%I', table_name))" in sql
    assert "to_regclass(format('public.%%I', table_name))" in sql
    assert "format('%I'" not in sql, (
        "literal PostgreSQL format markers must be escaped from psycopg2's "
        "percent-style parameter parser"
    )
    assert "unqualified_relation IS DISTINCT FROM public_relation" in sql
    assert "VALUES" in sql and "'candles'" not in sql, (
        "required table names must be bound as parameters, not interpolated "
        "into the SQL text"
    )
    assert params and "candles" in params


def _load_startup_probe(monkeypatch, fake_psycopg2, tmp_path):
    monkeypatch.syspath_prepend(str(DATA_UPDATER_SCRIPTS))
    monkeypatch.setitem(sys.modules, "psycopg2", fake_psycopg2)
    for module_name in ("startup_pg_ready_probe", "marketdata_dsn", "dsn"):
        monkeypatch.delitem(sys.modules, module_name, raising=False)

    # The real resolver checks fixed files before the file/env policy under test.
    import dsn

    monkeypatch.setitem(dsn._KIND_SECRETS, "marketdata", [str(tmp_path / "missing_dsn")])
    monkeypatch.setattr(dsn, "socket", types.SimpleNamespace(gethostname=lambda: "synthetic-updater"))
    for name in (
        "PG_MARKETDATA_DSN_FILE", "POSTGRES_DSN_FILE", "PG_MARKETDATA_DSN",
        "POSTGRES_DSN", "ALLOW_PG_DSN_ENV", "DBV3_STARTUP_PG_CONNECT_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)

    spec = importlib.util.spec_from_file_location("startup_pg_ready_probe", PG_READY_PROBE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_probe_fixture_isolation(tmp_path, monkeypatch):
    monkeypatch.setattr("socket.gethostname", lambda: "inherited-host")
    monkeypatch.setenv("PG_MARKETDATA_DSN_FILE", "/untrusted/file")
    monkeypatch.setenv("POSTGRES_DSN_FILE", "/untrusted/fallback")
    _load_startup_probe(monkeypatch, types.SimpleNamespace(), tmp_path)
    import dsn

    assert dsn._KIND_SECRETS["marketdata"] == [str(tmp_path / "missing_dsn")]
    with pytest.raises(dsn.DSNUnresolvedError, match=r"^\[synthetic-updater\]"):
        dsn.resolve_dsn("marketdata")
    assert "PG_MARKETDATA_DSN_FILE" not in os.environ
    assert "POSTGRES_DSN_FILE" not in os.environ


def test_startup_pg_ready_probe_rejects_direct_env_dsn_sources_without_allow(
    monkeypatch, tmp_path,
):
    connect_attempts: list[str] = []

    fake_psycopg2 = types.SimpleNamespace(
        connect=lambda dsn, *, connect_timeout: connect_attempts.append(dsn)
    )
    module = _load_startup_probe(monkeypatch, fake_psycopg2, tmp_path)

    monkeypatch.delenv("ALLOW_PG_DSN_ENV", raising=False)
    monkeypatch.setenv("PG_MARKETDATA_DSN", "postgresql://direct-marketdata")
    monkeypatch.setenv("POSTGRES_DSN", "postgresql://direct-postgres")

    assert module.main() == 1
    assert connect_attempts == [], (
        "readiness must fail before connecting when only writer-rejected direct "
        "DSN env vars are configured"
    )


def test_startup_pg_ready_probe_accepts_allowed_direct_env_dsn(monkeypatch, tmp_path):
    connect_attempts: list[str] = []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def cursor(self):
            return self

        def execute(self, _sql, _params=None):
            return None

        def fetchone(self):
            return (1,)

        def fetchall(self):
            return []

    fake_psycopg2 = types.SimpleNamespace(
        connect=lambda dsn, *, connect_timeout: connect_attempts.append(dsn)
        or FakeConnection()
    )
    module = _load_startup_probe(monkeypatch, fake_psycopg2, tmp_path)

    monkeypatch.setenv("ALLOW_PG_DSN_ENV", "1")
    monkeypatch.setenv("PG_MARKETDATA_DSN", "postgresql://direct-marketdata")

    assert module.main() == 0
    assert connect_attempts == ["postgresql://direct-marketdata"]


def test_startup_pg_ready_probe_accepts_marketdata_dsn_file(monkeypatch, tmp_path):
    connect_attempts: list[str] = []

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def cursor(self):
            return self

        def execute(self, _sql, _params=None):
            return None

        def fetchone(self):
            return (1,)

        def fetchall(self):
            return []

    fake_psycopg2 = types.SimpleNamespace(
        connect=lambda dsn, *, connect_timeout: connect_attempts.append(dsn)
        or FakeConnection()
    )
    module = _load_startup_probe(monkeypatch, fake_psycopg2, tmp_path)

    dsn_file = tmp_path / "pg_marketdata_dsn"
    dsn_file.write_text("postgresql://file-marketdata\n")
    monkeypatch.delenv("ALLOW_PG_DSN_ENV", raising=False)
    monkeypatch.setenv("PG_MARKETDATA_DSN_FILE", str(dsn_file))
    monkeypatch.setenv("PG_MARKETDATA_DSN", "postgresql://ignored-direct-marketdata")
    monkeypatch.setenv("POSTGRES_DSN", "postgresql://ignored-direct-postgres")

    assert module.main() == 0
    assert connect_attempts == ["postgresql://file-marketdata"]
