"""
E — Operational scripts (watchdog, backup, restore, daily-health,
security-audit, emergency-restart).
"""
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"

E_SCRIPTS = (
    "watchdog.sh",
    "backup.sh",
    "restore.sh",
    "daily-health.sh",
    "security-audit.sh",
    "emergency-restart.sh",
)


def test_all_scripts_present_and_executable():
    for name in E_SCRIPTS:
        s = SCRIPTS_DIR / name
        assert s.exists(), f"missing {name}"
        assert s.stat().st_mode & 0o111, f"{name} not executable"


def test_all_scripts_pass_syntax_check():
    for name in E_SCRIPTS:
        s = SCRIPTS_DIR / name
        result = subprocess.run(
            ["bash", "-n", str(s)],
            capture_output=True, text=True, timeout=10,
        )
        assert result.returncode == 0, f"{name} syntax error: {result.stderr}"


def test_scripts_resolve_repo_root_portably():
    """Every E script must use $(cd ../) for repo root, not a hardcoded path."""
    for name in E_SCRIPTS:
        s = (SCRIPTS_DIR / name).read_text()
        assert 'REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"' in s, (
            f"{name} must use the portable REPO_ROOT idiom"
        )


def test_no_v2_path_references_in_e_scripts():
    for name in E_SCRIPTS:
        s = (SCRIPTS_DIR / name).read_text()
        assert "/home/neelesh/Nautilus_Trader_V2" not in s, f"{name} references V2 directory"


def test_backup_uses_retention_env():
    s = (SCRIPTS_DIR / "backup.sh").read_text()
    assert "NT_V3_BACKUP_RETAIN" in s
    # Default retention documented
    assert ":-7}" in s or ":-7\"}" in s


def test_restore_requires_explicit_confirm():
    """Restore overwrites the DB; must prompt with a non-trivial confirmation."""
    s = (SCRIPTS_DIR / "restore.sh").read_text()
    assert 'Type \'restore\' to proceed' in s or 'Type "restore"' in s


def test_emergency_restart_does_graceful_strategy_stop():
    """Emergency restart must SIGTERM strategies first (give them time to flush)
    rather than docker kill — Strict-mode design avoids exec-based kill anyway."""
    s = (SCRIPTS_DIR / "emergency-restart.sh").read_text()
    assert "docker stop -t" in s
    assert "EMERGENCY_GRACE_SEC" in s


def test_security_audit_flags_unexpected_socket_mounts():
    """Only nt-v3-docker-socket-proxy should mount /var/run/docker.sock."""
    s = (SCRIPTS_DIR / "security-audit.sh").read_text()
    assert "nt-v3-docker-socket-proxy" in s
    assert "UNEXPECTED docker.sock" in s


def test_watchdog_uses_label_discovery_like_health_monitor():
    s = (SCRIPTS_DIR / "watchdog.sh").read_text()
    assert "nautilus.monitor=true" in s


def test_daily_health_queries_v3_pg_defaults():
    s = (SCRIPTS_DIR / "daily-health.sh").read_text()
    assert "V3_PG_USER" in s
    assert "nt_trading_ops" in s
    assert "nt_trading" in s
    # Must not query V2 defaults
    assert "nautilus_user" not in s.split("# Cron:", 1)[1].split("set -", 1)[0]
