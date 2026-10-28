"""A2.T3 / AUD-023 — assert_alembic_at_head() 3-state error message gate.

Per Round-2 audit Lens-4 CRITICAL-3: `assert_alembic_at_head()` in
nui/manager/db.py distinguishes 3 boot-time states for the operator:

  - db_head is None → alembic_version table empty (first-run state after
    A2.T3 deploy WITHOUT 02c_alembic_baseline_stamp.sql having applied).
    Error tells operator to run `alembic stamp 001_baseline`.
  - db_head is a revision NOT in the manager's bundled alembic/versions/
    → manager image rolled back past a migration the DB already applied.
    Error tells operator to roll the image FORWARD or downgrade the DB.
  - db_head differs from expected_head but is a known revision → DB is
    on a different head than the manager's bundled code expects.
    Error tells operator to `alembic upgrade head`.

This test mocks psycopg2 + alembic ScriptDirectory so the 3 branches
are exercised WITHOUT a live PG. Verifies each error message contains
the actionable command operators need at 3am.

Always-on (no PG dependency; uses unittest.mock).

Skip-clean if `alembic` package isn't installed (defensive — manager's
requirements.txt installs it, but the test venv may not).
"""
from __future__ import annotations

import ast
import pathlib
import sys
from unittest import mock

import pytest

# Make `nui` importable so `from nui.manager.db import assert_alembic_at_head`
# resolves the same way the manager container does at boot.
REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    # Import real submodules: the repository's local ``alembic/`` directory is
    # a namespace package and must not be mistaken for the installed library.
    import alembic.config  # noqa: F401
    import alembic.runtime.migration  # noqa: F401
    import alembic.script  # noqa: F401
except ImportError:
    HAS_ALEMBIC = False
else:
    HAS_ALEMBIC = True


def _revision_metadata(migration: pathlib.Path) -> tuple[str, tuple[str, ...]]:
    """Parse literal Alembic metadata, including annotated assignments."""
    tree = ast.parse(migration.read_text(encoding="utf-8"), filename=str(migration))
    assignments: dict[str, ast.expr] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {
                    "revision",
                    "down_revision",
                }:
                    assignments[target.id] = node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id in {"revision", "down_revision"}
            and node.value is not None
        ):
            assignments[node.target.id] = node.value

    assert "revision" in assignments, f"unparseable revision declaration: {migration}"
    assert "down_revision" in assignments, (
        f"unparseable down_revision declaration: {migration}"
    )
    try:
        revision = ast.literal_eval(assignments["revision"])
        down_revision = ast.literal_eval(assignments["down_revision"])
    except (ValueError, TypeError, SyntaxError) as exc:
        raise AssertionError(f"non-literal revision metadata: {migration}") from exc
    assert isinstance(revision, str) and revision, migration
    if down_revision is None:
        predecessors: tuple[str, ...] = ()
    elif isinstance(down_revision, str):
        predecessors = (down_revision,)
    else:
        assert isinstance(down_revision, (tuple, list)), migration
        assert all(isinstance(item, str) and item for item in down_revision), migration
        predecessors = tuple(down_revision)
    return revision, predecessors


def test_revision_metadata_parser_accepts_annotations_and_rejects_dynamic_values(
    tmp_path: pathlib.Path,
) -> None:
    annotated = tmp_path / "annotated.py"
    annotated.write_text(
        'revision: str = "014_position_capacity_claims"\n'
        'down_revision: str | None = "013_accounting_transfer_type"\n',
        encoding="utf-8",
    )
    assert _revision_metadata(annotated) == (
        "014_position_capacity_claims",
        ("013_accounting_transfer_type",),
    )

    dynamic = tmp_path / "dynamic.py"
    dynamic.write_text(
        'revision = make_revision()\ndown_revision = "013_accounting_transfer_type"\n',
        encoding="utf-8",
    )
    with pytest.raises(AssertionError, match="non-literal revision metadata"):
        _revision_metadata(dynamic)


def test_repository_has_exactly_one_position_capacity_head():
    """Fleet-capacity migration must extend 013, never fork Alembic history."""
    versions = REPO_ROOT / "alembic" / "versions"
    revisions: set[str] = set()
    predecessors: set[str] = set()
    for migration in versions.glob("*.py"):
        revision, down_revisions = _revision_metadata(migration)
        assert revision not in revisions, f"duplicate Alembic revision: {revision}"
        revisions.add(revision)
        predecessors.update(down_revisions)

    assert revisions - predecessors == {"014_position_capacity_claims"}


@pytest.fixture
def fake_alembic_environment(tmp_path, monkeypatch):
    """Build a minimal alembic/ directory + versions/ + a fake migration
    pair so ScriptDirectory.from_config can resolve a head."""
    alembic_dir = tmp_path / "alembic"
    versions_dir = alembic_dir / "versions"
    versions_dir.mkdir(parents=True)
    (alembic_dir / "alembic.ini").write_text(
        "[alembic]\n"
        f"script_location = {alembic_dir}\n"
        "sqlalchemy.url = postgresql://placeholder/\n"
    )
    # A fake baseline revision so ScriptDirectory has something to walk.
    (versions_dir / "001_baseline.py").write_text(
        '"""baseline"""\n'
        'revision = "001_baseline"\n'
        "down_revision = None\n"
        "branch_labels = None\n"
        "depends_on = None\n"
        "def upgrade(): pass\n"
        "def downgrade(): pass\n"
    )
    monkeypatch.setenv("ALEMBIC_CONFIG_PATH", str(alembic_dir / "alembic.ini"))
    monkeypatch.setenv(
        "TRADING_OPS_DSN",
        "postgresql://fixture:fixture@127.0.0.1:5432/fixture",
    )
    # assert_alembic_at_head now probes through a short-lived SQLAlchemy engine.
    # Keep these message tests connection-free while MigrationContext is mocked
    # below to provide each exact database-head scenario.
    with mock.patch("sqlalchemy.create_engine") as create_engine:
        create_engine.return_value.connect.return_value.__enter__.return_value = (
            mock.Mock()
        )
        yield alembic_dir / "alembic.ini"


def _import_assert():
    """Import `assert_alembic_at_head` lazily so the importorskip above runs
    first. Returns the function (or raises ImportError if the manager
    module isn't reachable, which is fine during early A2.T3 development
    before nui/manager/db.py has been wired)."""
    from nui.manager.db import assert_alembic_at_head  # type: ignore
    return assert_alembic_at_head


@pytest.mark.skipif(
    not HAS_ALEMBIC or not (REPO_ROOT / "nui" / "manager" / "db.py").exists(),
    reason="Alembic library or nui/manager/db.py is not installed locally.",
)
def test_case_a_db_head_none_says_run_stamp(fake_alembic_environment):
    """Case A: alembic_version row missing → error mentions `stamp 001_baseline`."""
    assert_at_head = _import_assert()
    try:
        from nui.manager import db as mgr_db
    except ImportError:
        pytest.skip("nui/manager/db.py not importable yet")

    fake_ctx = mock.Mock()
    fake_ctx.get_current_revision.return_value = None

    with mock.patch.object(mgr_db, "psycopg2") as mock_pg:
        mock_pg.connect.return_value.__enter__.return_value.cursor.return_value = (
            mock.Mock()
        )
        with mock.patch(
            "alembic.runtime.migration.MigrationContext.configure",
            return_value=fake_ctx,
        ):
            with pytest.raises(RuntimeError) as exc_info:
                assert_at_head()

    msg = str(exc_info.value)
    assert "stamp" in msg.lower() and "001_baseline" in msg, (
        f"Case A error message must tell operator to run "
        f"`alembic stamp 001_baseline`. Got: {msg!r}"
    )


@pytest.mark.skipif(
    not HAS_ALEMBIC or not (REPO_ROOT / "nui" / "manager" / "db.py").exists(),
    reason="Alembic library or nui/manager/db.py is not installed locally.",
)
def test_case_b_db_head_unknown_says_rolled_back(fake_alembic_environment):
    """Case B: db_head is a revision unknown to manager image → error
    mentions rollback / roll forward instruction."""
    assert_at_head = _import_assert()
    try:
        from nui.manager import db as mgr_db
    except ImportError:
        pytest.skip("nui/manager/db.py not importable yet")

    fake_ctx = mock.Mock()
    fake_ctx.get_current_revision.return_value = "999_not_in_our_versions"

    with mock.patch.object(mgr_db, "psycopg2") as mock_pg:
        mock_pg.connect.return_value.__enter__.return_value.cursor.return_value = (
            mock.Mock()
        )
        with mock.patch(
            "alembic.runtime.migration.MigrationContext.configure",
            return_value=fake_ctx,
        ):
            with pytest.raises(RuntimeError) as exc_info:
                assert_at_head()

    msg = str(exc_info.value).lower()
    assert (
        "unknown" in msg or "rolled back" in msg or "roll" in msg
    ), (
        f"Case B error message must tell operator the DB head is unknown "
        f"(image rolled back past it). Got: {exc_info.value!r}"
    )


@pytest.mark.skipif(
    not HAS_ALEMBIC or not (REPO_ROOT / "nui" / "manager" / "db.py").exists(),
    reason="Alembic library or nui/manager/db.py is not installed locally.",
)
def test_case_c_db_head_mismatch_says_upgrade(fake_alembic_environment):
    """Case C: db_head is known but differs from expected_head → error
    mentions `alembic upgrade head`. With our fake_alembic_environment we
    only have one revision (001_baseline), so we can simulate Case C by
    making the DB head 'older' than expected — but with a single-revision
    setup the simplest contrast is db_head=None vs db_head=expected.
    Practical Case C requires a multi-revision script; we exercise the
    `db_head != expected_head` branch by mocking script.get_current_head
    to return a different revision than db_head."""
    assert_at_head = _import_assert()
    try:
        from nui.manager import db as mgr_db
    except ImportError:
        pytest.skip("nui/manager/db.py not importable yet")

    fake_ctx = mock.Mock()
    fake_ctx.get_current_revision.return_value = "001_baseline"

    fake_script = mock.Mock()
    fake_script.get_current_head.return_value = "002_some_future_migration"
    # Make 001_baseline a "known revision" so we don't trip Case B.
    fake_rev = mock.Mock()
    fake_rev.revision = "001_baseline"
    fake_script.walk_revisions.return_value = [fake_rev]

    with mock.patch.object(mgr_db, "psycopg2") as mock_pg:
        mock_pg.connect.return_value.__enter__.return_value.cursor.return_value = (
            mock.Mock()
        )
        with mock.patch(
            "alembic.script.ScriptDirectory.from_config",
            return_value=fake_script,
        ), mock.patch(
            "alembic.runtime.migration.MigrationContext.configure",
            return_value=fake_ctx,
        ):
            with pytest.raises(RuntimeError) as exc_info:
                assert_at_head()

    msg = str(exc_info.value).lower()
    assert "upgrade" in msg, (
        f"Case C error message must tell operator to `alembic upgrade head`. "
        f"Got: {exc_info.value!r}"
    )
