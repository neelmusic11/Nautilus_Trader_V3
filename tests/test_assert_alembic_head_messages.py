"""A2.T3 / AUD-023 — assert_alembic_at_head() 3-state error message gate.

Per Round-2 audit Lens-4 CRITICAL-3: `assert_alembic_at_head()` in
nui/manager/db.py distinguishes 3 boot-time states for the operator:

  - db_head is None → alembic_version table empty (first-run state after
    A2.T3 deploy WITHOUT 02c_alembic_baseline_stamp.sql having applied).
    The legacy error describes initialization and the resulting stamp.
  - db_head is a revision NOT in the manager's bundled alembic/versions/
    → manager image rolled back past a migration the DB already applied.
    The legacy error describes rolling forward and warns against downgrade.
  - db_head differs from expected_head but is a known revision → DB is
    on a different head than the manager's bundled code expects.
    Error tells operator to `alembic upgrade head`.

The revision graph is real and temporary. Only the engine factory,
DSN provider and revision read are synthetic. Missing dependencies
must fail this required suite, not turn diagnostics into skips.
"""
from __future__ import annotations

from unittest import mock

import pytest
import sqlalchemy
from alembic.runtime.migration import MigrationContext
from sqlalchemy.pool import NullPool

from nui.manager import db


@pytest.fixture
def head_probe(tmp_path, monkeypatch):
    """Use actual Alembic script discovery, never a database or migration."""
    versions = tmp_path / "versions"
    versions.mkdir()
    config = tmp_path / "alembic.ini"
    config.write_text("[alembic]\nscript_location = %(here)s\n", encoding="utf-8")
    for revision, parent in (
        ("001_baseline", None),
        ("002_some_future_migration", "001_baseline"),
    ):
        (versions / f"{revision}.py").write_text(
            f"revision = {revision!r}\ndown_revision = {parent!r}\n",
            encoding="utf-8",
        )
    monkeypatch.setenv("ALEMBIC_CONFIG_PATH", str(config))
    dsn = "postgresql+synthetic://offline.invalid/diagnostics"
    with (
        mock.patch.object(db, "get_db_dsn", return_value=dsn) as get_dsn,
        mock.patch.object(sqlalchemy, "create_engine") as create,
        mock.patch.object(MigrationContext, "configure") as configure,
    ):
        yield configure.return_value.get_current_revision
        get_dsn.assert_called_once_with()
        create.assert_called_once_with(dsn, connect_args={"connect_timeout": 10}, poolclass=NullPool)
        engine = create.return_value
        engine.connect.assert_called_once_with()
        connection = engine.connect.return_value.__enter__.return_value
        configure.assert_called_once_with(connection)
        configure.return_value.get_current_revision.assert_called_once_with()
        engine.connect.return_value.__exit__.assert_called_once()
        engine.dispose.assert_called_once_with()


def test_case_a_db_head_none_says_run_stamp(head_probe):
    head_probe.return_value = None
    with pytest.raises(RuntimeError) as error:
        db.assert_alembic_at_head()
    message = str(error.value)
    assert "stamp 001_baseline" in message
    assert "./scripts/init-db.sh" in message
    assert "expected_head='002_some_future_migration'" in message


def test_case_b_db_head_unknown_says_rolled_back(head_probe):
    head_probe.return_value = "999_not_in_our_versions"
    with pytest.raises(RuntimeError) as error:
        db.assert_alembic_at_head()
    message = str(error.value)
    assert "'999_not_in_our_versions' is unknown" in message
    assert "rolled back" in message and "roll the image FORWARD" in message
    assert "DO NOT downgrade unless" in message
    assert "expected_head='002_some_future_migration'" in message


def test_case_c_db_head_mismatch_says_upgrade(head_probe, tmp_path):
    head_probe.return_value = "001_baseline"
    with pytest.raises(RuntimeError) as error:
        db.assert_alembic_at_head()
    message = str(error.value)
    assert "'001_baseline' != expected '002_some_future_migration'" in message
    assert f"alembic -c {tmp_path / 'alembic.ini'} upgrade head" in message


def test_matching_head_accepts_current_revision(head_probe):
    head_probe.return_value = "002_some_future_migration"
    assert db.assert_alembic_at_head() is None
