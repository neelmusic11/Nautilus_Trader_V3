"""A2.T3 / AUD-023 — alembic baseline file integrity gate.

Asserts the baseline migration file at `alembic/versions/001_baseline.py`
exists, parses as valid Python, and declares the expected revision
metadata (`revision='001_baseline'`, `down_revision=None`).

If this test fails, someone deleted or renamed the baseline migration.
The migration ledger's expected_head will diverge from `alembic` ScriptDirectory's
head, and manager boot will refuse to serve.

Always-on (no PG dependency, no alembic-package dependency — uses ast).
"""
from __future__ import annotations

import ast
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
BASELINE = REPO_ROOT / "alembic" / "versions" / "001_baseline.py"


def _extract_module_assignments(path: pathlib.Path) -> dict[str, object]:
    """Parse the file and return module-level `name = literal` assignments."""
    tree = ast.parse(path.read_text(), filename=str(path))
    out: dict[str, object] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name):
                try:
                    out[target.id] = ast.literal_eval(node.value)
                except (ValueError, SyntaxError):
                    pass  # non-literal value, skip
    return out


def test_baseline_file_exists() -> None:
    """`alembic/versions/001_baseline.py` is present."""
    assert BASELINE.exists(), (
        f"{BASELINE} missing — A2.T3 baseline migration deleted? "
        f"Restore from git before deploying."
    )


def test_baseline_revision_metadata() -> None:
    """Baseline declares `revision='001_baseline'` + `down_revision=None`."""
    assigns = _extract_module_assignments(BASELINE)
    assert assigns.get("revision") == "001_baseline", (
        f"{BASELINE}: expected `revision = '001_baseline'`, got "
        f"{assigns.get('revision')!r}. Renaming the baseline breaks the "
        f"alembic_version row seeded in 02c_alembic_baseline_stamp.sql."
    )
    assert assigns.get("down_revision") is None, (
        f"{BASELINE}: expected `down_revision = None` (baseline has no "
        f"predecessor), got {assigns.get('down_revision')!r}."
    )


def test_baseline_has_upgrade_downgrade() -> None:
    """Baseline defines both `upgrade()` and `downgrade()` callables."""
    tree = ast.parse(BASELINE.read_text(), filename=str(BASELINE))
    func_names = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    assert "upgrade" in func_names, f"{BASELINE} missing upgrade() function"
    assert "downgrade" in func_names, f"{BASELINE} missing downgrade() function"
