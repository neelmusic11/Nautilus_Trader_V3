"""Disposable-PostgreSQL regression tests for migration-57 object provenance."""
from __future__ import annotations

import pathlib
import subprocess

from tests.test_initdb_replay import fresh_initdb_container


ROOT = pathlib.Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "postgres" / "init" / "57_restart_drawdown_baselines.sql"
ROLLBACK = ROOT / "postgres" / "rollback" / "57_restart_drawdown_baselines.rollback.sql"


def _psql_script(container: str, script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "docker", "exec", "-i", container,
            "psql", "-v", "ON_ERROR_STOP=1", "-U", "nt_trading_ops", "-d", "nt_trading",
        ],
        input=script,
        text=True,
        capture_output=True,
        check=False,
    )


def _replace_trigger_without_marker(container: str) -> None:
    replacement = _psql_script(
        container,
        """
        DROP TRIGGER trg_finalize_restart_drawdown_baseline ON public.equity_snapshots;
        CREATE TRIGGER trg_finalize_restart_drawdown_baseline
        AFTER INSERT ON public.equity_snapshots
        FOR EACH ROW EXECUTE FUNCTION public.finalize_restart_drawdown_baseline_from_snapshot();
        """,
    )
    assert replacement.returncode == 0, replacement.stderr


def test_trigger_replacement_without_marker_is_refused_by_rerun_and_rollback(
    fresh_initdb_container: str,
) -> None:
    """A ledger row must not let a replacement trigger be adopted or dropped."""
    _replace_trigger_without_marker(fresh_initdb_container)

    rerun = _psql_script(fresh_initdb_container, MIGRATION.read_text(encoding="utf-8"))
    assert rerun.returncode != 0
    assert "migration-57 object provenance mismatch" in (rerun.stdout + rerun.stderr)

    # Recreate the unmarked replacement in case an unsafe rerun repaired it;
    # rollback must independently reject the same provenance loss.
    _replace_trigger_without_marker(fresh_initdb_container)
    rollback = _psql_script(fresh_initdb_container, ROLLBACK.read_text(encoding="utf-8"))
    assert rollback.returncode != 0
    assert "rollback refused: migration-57 object provenance mismatch" in (
        rollback.stdout + rollback.stderr
    )
