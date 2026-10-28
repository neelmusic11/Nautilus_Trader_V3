"""
B1 — V3 telegram-relay port (events → Telegram + bot commands + kill switch +
auto-remediation + daily summary).

Native PG: zero SQLite. Docker API access via Strict-mode docker-socket-proxy.
"""
import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RELAY_DIR = REPO_ROOT / "ops" / "telegram-relay"
COMPOSE   = REPO_ROOT / "docker-compose.yml"


# ─────────── Directory + files ───────────

def test_relay_dir_self_contained():
    assert RELAY_DIR.is_dir()
    required = (
        "Dockerfile", "requirements.txt",
        "relay.py", "bot_handler.py", "queries.py", "formatter.py", "sender.py",
        "rate_limiter.py", "mute_state.py", "chat_id_store.py", "event_schema.py",
        "pg_subscriber.py", "pg_live_trades.py", "commands_writer.py",
        "kill_switch_daemon.py", "auto_remediation.py", "docker_listener.py",
        "data_staleness_poller.py", "stats_poller.py", "margin_poller.py",
        "daily_summary.py",
    )
    for name in required:
        assert (RELAY_DIR / name).exists(), f"missing {name}"


def test_root_dockerignore_allows_relay_build_context():
    """Compose builds the relay from the repo root, so its subtree must survive."""
    patterns = (REPO_ROOT / ".dockerignore").read_text().splitlines()
    assert "!ops/" in patterns
    assert "!ops/telegram-relay/" in patterns
    assert "!ops/telegram-relay/**" in patterns


# ─────────── Native PG (no SQLite) ───────────

def test_no_sqlite_imports_anywhere():
    """The whole point of B1 native rewrite: zero sqlite3 imports."""
    offenders: list[str] = []
    for f in RELAY_DIR.glob("*.py"):
        text = f.read_text()
        for lineno, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if re.match(r"^(import\s+sqlite3|from\s+sqlite3\s)", stripped):
                offenders.append(f"{f.name}:{lineno}: {stripped}")
    assert not offenders, "sqlite3 still imported:\n" + "\n".join(offenders)


def test_no_sqlite_paths_referenced():
    """No hardcoded SQLite file paths like /app/db/*.sqlite or NUI_DB_PATH default."""
    offenders: list[str] = []
    for f in RELAY_DIR.glob("*.py"):
        text = f.read_text()
        if "/app/db/" in text:
            offenders.append(f"{f.name} references /app/db/")
        if 'sqlite3.connect(' in text:
            offenders.append(f"{f.name} calls sqlite3.connect")
    assert not offenders, "\n".join(offenders)


def test_commands_writer_targets_v3_pg_tables():
    """commands_writer must write to V3 native tables."""
    src = (RELAY_DIR / "commands_writer.py").read_text()
    # Strategy command queue → nui_commands (the table strategies poll)
    assert "INSERT INTO nui_commands" in src
    # Audit → nui_audit_log (V2-identical schema in V3)
    assert "INSERT INTO nui_audit_log" in src
    # Lifecycle command_log was dropped in T-P2-09 (Wave 4) — the writer is removed;
    # command lifecycle is fully covered by nui_commands + nui_audit_log. Guard both
    # the INSERT and the helper so a reformatted/dynamic reintroduction is caught too.
    assert "INSERT INTO command_log" not in src
    assert "_write_command_log" not in src
    # Outbound deliveries → notification_events (V3 native)
    assert "INSERT INTO notification_events" in src
    # Telegram offset persistence → relay_state
    assert "INSERT INTO relay_state" in src


def test_queries_uses_psycopg2_only():
    src = (RELAY_DIR / "queries.py").read_text()
    assert "import psycopg2" in src
    assert "import sqlite3" not in src
    # Trade queries must delegate to pg_live_trades, not to per-strategy SQLite
    assert "_open_trades_dbs" not in src
    assert "_open_trade_db" not in src


def test_pg_live_trades_dsn_resolution_handles_v3_env_pattern():
    """pg_live_trades._read_dsn must follow `*_DSN_FILE` env vars (the V3
    native pattern compose wires) — not just hardcoded /run/secrets/<name>
    paths. Regression: /status was reporting 0 positions because the relay
    container has the secret mounted at /run/secrets/pg_dsn and exports
    TRADING_OPS_DSN_FILE=/run/secrets/pg_dsn, but the resolver only knew
    about the V2-style fixed paths.

    Post AUD-025 (2026-05-25): _read_dsn now delegates to the canonical
    resolver in ops/telegram-relay/dsn.py (byte-identical to nui/sdk/dsn.py,
    enforced by tests/test_dsn_resolver_drift.py). Validation split into
    two parts: (a) the caller imports the canonical resolver; (b) the
    canonical resolver's source declares the env vars + secret paths.
    """
    src = (RELAY_DIR / "pg_live_trades.py").read_text()
    assert "from dsn import resolve_dsn_or_none" in src, \
        "pg_live_trades._read_dsn must delegate to canonical resolve_dsn_or_none"

    dsn_src = (RELAY_DIR / "dsn.py").read_text()
    # Canonical resolver must consult the V3-native env vars + the actual
    # V3 secret mount path for the trading_ops kind.
    for env_var in ("TRADING_OPS_DSN_FILE", "POSTGRES_DSN_FILE",
                    "PG_MARKETDATA_DSN_FILE"):
        assert env_var in dsn_src, f"canonical resolver must consult {env_var}"
    assert "/run/secrets/pg_dsn" in dsn_src, \
        "canonical resolver must check /run/secrets/pg_dsn (V3 actual mount)"


def test_margin_poller_uses_pg():
    src = (RELAY_DIR / "margin_poller.py").read_text()
    assert "import psycopg2" in src
    assert "import sqlite3" not in src
    assert "FROM metadata" in src
    assert "/app/db/" not in src


def test_bot_handler_audit_query_is_pg_native():
    """bot_handler._cmd_audit must hit V3's nui_audit_log via psycopg2."""
    src = (RELAY_DIR / "bot_handler.py").read_text()
    # Anchor on the def, not call sites — split on `async def _cmd_audit`
    audit_block = src.split("async def _cmd_audit", 1)[1].split("\n    async def ", 1)[0]
    assert "psycopg2" in audit_block
    assert "nui_audit_log" in audit_block
    assert "sqlite3.connect" not in audit_block


def test_bot_handler_is_paused_is_pg_native():
    src = (RELAY_DIR / "bot_handler.py").read_text()
    paused_block = src.split("def _is_paused", 1)[1].split("\ndef ", 1)[0]
    assert "psycopg2" in paused_block
    assert "FROM metadata" in paused_block
    assert "sqlite3" not in paused_block


# ─────────── Docker via Strict proxy (no socket mount) ───────────

def test_dockerfile_does_not_mount_socket():
    """V3 relay reaches Docker via DOCKER_HOST proxy — no group_add, no socket."""
    df = (RELAY_DIR / "Dockerfile").read_text()
    assert "/var/run/docker.sock" not in df


def test_compose_relay_has_no_socket_mount():
    text = COMPOSE.read_text()
    relay_block = text.split("telegram-relay:\n", 1)[1].split("\n  health-monitor", 1)[0]
    assert "/var/run/docker.sock" not in relay_block, (
        "telegram-relay must reach Docker via docker-socket-proxy, no direct mount"
    )


def test_compose_relay_uses_docker_host_env():
    text = COMPOSE.read_text()
    relay_block = text.split("telegram-relay:\n", 1)[1].split("\n  health-monitor", 1)[0]
    assert "tcp://docker-socket-proxy:2375" in relay_block


def test_compose_relay_depends_on_proxy_and_postgres():
    text = COMPOSE.read_text()
    relay_block = text.split("telegram-relay:\n", 1)[1].split("\n  health-monitor", 1)[0]
    assert "postgres:" in relay_block and "service_healthy" in relay_block
    assert "docker-socket-proxy:" in relay_block


# ─────────── Migration 28 wires up the new tables ───────────

def test_migration_28_present():
    f = REPO_ROOT / "postgres" / "init" / "28_telegram_relay_tables.sql"
    assert f.exists(), "postgres/init/28_telegram_relay_tables.sql missing"
    sql = f.read_text()
    assert "CREATE TABLE IF NOT EXISTS command_log" in sql
    assert "CREATE TABLE IF NOT EXISTS relay_state" in sql


def test_migration_28_has_rollback():
    f = REPO_ROOT / "postgres" / "rollback" / "28_telegram_relay_tables.rollback.sql"
    assert f.exists()
    sql = f.read_text()
    assert "DROP TABLE IF EXISTS command_log" in sql
    assert "DROP TABLE IF EXISTS relay_state" in sql


# ─────────── Compile + syntax ───────────

def test_all_relay_python_files_compile():
    for f in RELAY_DIR.glob("*.py"):
        result = subprocess.run(
            ["python3", "-m", "py_compile", str(f)],
            capture_output=True, text=True, timeout=15,
        )
        assert result.returncode == 0, f"{f.name} fails compile:\n{result.stderr}"


def test_all_relay_shell_scripts_pass_syntax():
    for f in RELAY_DIR.glob("*.sh"):
        result = subprocess.run(
            ["bash", "-n", str(f)],
            capture_output=True, text=True, timeout=10,
        )
        assert result.returncode == 0, f"{f.name}: {result.stderr}"


def test_relay_image_buildable_from_repo_relative_context():
    """Smoke: the build context is repo-relative (caught by portability suite,
    re-asserted here for completeness)."""
    text = COMPOSE.read_text()
    relay_block = text.split("telegram-relay:\n", 1)[1].split("\n  health-monitor", 1)[0]
    assert "context: ." in relay_block
    assert "dockerfile: ops/telegram-relay/Dockerfile" in relay_block
