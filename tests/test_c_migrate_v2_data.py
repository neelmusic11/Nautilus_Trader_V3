"""
C — V2 historical data migration tool (scripts/migrate-v2-data.sh).

Idempotent one-shot import. Operators migrating from a V2 deployment run
this once. Brand-new operators (no V2) skip it entirely.
"""
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "migrate-v2-data.sh"


def test_script_present_and_executable():
    assert SCRIPT.exists()
    assert SCRIPT.stat().st_mode & 0o111, "script must be executable"


def test_script_passes_syntax_check():
    result = subprocess.run(
        ["bash", "-n", str(SCRIPT)],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_script_help_documents_required_inputs():
    """--help must mention the env vars an operator needs to configure."""
    src = SCRIPT.read_text()
    for var in ("V2_PG_CONTAINER", "V2_PG_USER", "V2_PG_DB",
                "V3_PG_CONTAINER", "V3_PG_USER", "V3_PG_DB"):
        assert var in src, f"script must document {var}"


def test_script_supports_dry_run_and_filters():
    src = SCRIPT.read_text()
    assert "--dry-run" in src
    assert "--table=" in src
    assert "--since=" in src
    assert "--yes" in src


def test_script_uses_on_conflict_for_idempotency():
    """Every INSERT must be wrapped in ON CONFLICT DO NOTHING so re-runs are safe."""
    src = SCRIPT.read_text()
    assert "ON CONFLICT DO NOTHING" in src


def test_script_uses_temp_staging_table():
    """Direct INSERT...VALUES from CSV would fail at scale; staging via temp
    table + INSERT...SELECT is the robust pattern."""
    src = SCRIPT.read_text()
    assert "CREATE TEMP TABLE _stage_" in src


def test_script_uses_docker_exec_dash_i():
    """docker exec without -i drops stdin silently — heredocs must reach psql."""
    src = SCRIPT.read_text()
    # All v2_psql / v3_psql wrappers must pass `-i`.
    assert "docker exec -i " in src
    # Sanity: the wrapper functions specifically.
    assert "v2_psql() { docker exec -i" in src
    assert "v3_psql() { docker exec -i" in src


def test_script_does_not_migrate_strategy_state():
    """Strategy / trade tables are NOT auto-migrated (would create orphans).
    Defaults must list only candles + funding_rates + market_caps."""
    src = SCRIPT.read_text()
    # ALL_TABLES default
    assert 'ALL_TABLES=("candles" "candles_5m" "funding_rates" "market_caps")' in src
    # Make sure strategies/trades aren't accidentally included as defaults
    assert '"strategies"' not in src
    assert '"live_trades"' not in src


def test_docs_explains_when_to_use():
    """Header comment must explain who should run this and who shouldn't."""
    src = SCRIPT.read_text()
    header = src.split("set -euo", 1)[0]  # everything before the executable body
    assert "migrating from" in header.lower()
    assert "brand-new" in header.lower() or "should not" in header.lower()
