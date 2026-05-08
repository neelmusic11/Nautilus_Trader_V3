"""
H — Every postgres/init/NN_*.sql forward migration has a corresponding
postgres/rollback/NN_*.rollback.sql script.
"""
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
INIT_DIR = REPO_ROOT / "postgres" / "init"
ROLLBACK_DIR = REPO_ROOT / "postgres" / "rollback"


def _init_files() -> list[Path]:
    # Match both NN_*.sql (e.g. 27_manager_tables.sql) and NNa_*.sql
    # (e.g. 02a_pgbackrest_role.sql) — the suffix-letter variant is reserved
    # for fix-up migrations that must run between two existing numbered
    # scripts without renumbering everything below.
    nn = INIT_DIR.glob("[0-9][0-9]_*.sql")
    nna = INIT_DIR.glob("[0-9][0-9][a-z]_*.sql")
    return sorted({*nn, *nna})


def test_rollback_dir_exists():
    assert ROLLBACK_DIR.is_dir()


def test_every_init_has_a_rollback():
    missing: list[str] = []
    for init in _init_files():
        # 27_manager_tables.sql -> 27_manager_tables.rollback.sql
        stem = init.stem  # e.g. 27_manager_tables
        rollback = ROLLBACK_DIR / f"{stem}.rollback.sql"
        if not rollback.exists():
            missing.append(stem)
    assert not missing, f"Missing rollback files for: {missing}"


def test_every_rollback_corresponds_to_an_init():
    """No orphan rollbacks (forward migration was renamed/removed)."""
    init_stems = {p.stem for p in _init_files()}
    orphans: list[str] = []
    for r in ROLLBACK_DIR.glob("*.rollback.sql"):
        # 27_manager_tables.rollback.sql -> 27_manager_tables
        stem = r.name.removesuffix(".rollback.sql")
        if stem not in init_stems:
            orphans.append(r.name)
    assert not orphans, f"Orphan rollback files (no matching init): {orphans}"


def test_rollbacks_are_idempotent():
    """Every rollback must use IF EXISTS / IF NOT EXISTS clauses so it's
    safe to re-run."""
    offenders: list[str] = []
    for r in ROLLBACK_DIR.glob("*.rollback.sql"):
        text = r.read_text()
        # Strip comments
        body = "\n".join(
            line for line in text.splitlines() if not line.strip().startswith("--")
        )
        # Every DROP must be `DROP ... IF EXISTS` (skip files that don't drop anything)
        for line in body.splitlines():
            stripped = line.strip().upper()
            if not stripped.startswith(("DROP TABLE", "DROP INDEX", "DROP TRIGGER",
                                         "DROP FUNCTION", "DROP VIEW")):
                continue
            if "IF EXISTS" not in stripped:
                offenders.append(f"{r.name}: {line.strip()[:100]}")
    assert not offenders, "non-idempotent DROP without IF EXISTS:\n" + "\n".join(offenders)


def test_alter_drop_column_uses_if_exists():
    offenders: list[str] = []
    for r in ROLLBACK_DIR.glob("*.rollback.sql"):
        for lineno, line in enumerate(r.read_text().splitlines(), 1):
            stripped = line.strip().upper()
            if "ALTER TABLE" in stripped and "DROP COLUMN" in stripped:
                if "IF EXISTS" not in stripped:
                    offenders.append(f"{r.name}:{lineno}: {line.strip()[:100]}")
    assert not offenders, "ALTER TABLE DROP COLUMN without IF EXISTS:\n" + "\n".join(offenders)


def test_readme_present():
    assert (ROLLBACK_DIR / "README.md").exists()


def test_readme_warns_about_data_loss():
    text = (ROLLBACK_DIR / "README.md").read_text().lower()
    assert "destructive" in text or "destroys" in text or "destroyed" in text
    assert "backup" in text


def test_rollback_files_have_descriptive_header_comment():
    """Every rollback must mention which init file it reverses."""
    offenders: list[str] = []
    for r in ROLLBACK_DIR.glob("*.rollback.sql"):
        text = r.read_text()
        first_lines = "\n".join(text.splitlines()[:5])
        # Each rollback should reference its forward init by name in a comment
        forward_name = r.name.replace(".rollback.sql", ".sql")
        if forward_name not in first_lines:
            offenders.append(r.name)
    assert not offenders, "rollbacks missing forward-migration reference in header:\n" + "\n".join(offenders)
