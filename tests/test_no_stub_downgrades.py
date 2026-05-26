"""A2.T3 / AUD-023 — no-stub-downgrade gate.

Per Round-2 audit Lens-5 Scenario C: a post-baseline migration that ships
with a stub `downgrade()` (empty `pass`, `NotImplementedError`, or `...`)
silently traps prod in the new schema state — there's no working path
back to the prior revision. This gate AST-parses every migration's
downgrade() body and rejects stubs.

The baseline migration `001_baseline.py` is EXEMPT — its downgrade raises
RuntimeError deliberately because pre-baseline schema lives in
postgres/init/*.sql, not in Alembic's revision graph.

Always-on (no PG dependency).
"""
from __future__ import annotations

import ast
import pathlib

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSIONS = REPO_ROOT / "alembic" / "versions"
BASELINE_FILENAME = "001_baseline.py"


def _migration_files() -> list[pathlib.Path]:
    """All .py files in alembic/versions/ except __init__.py."""
    if not VERSIONS.exists():
        return []
    return sorted(p for p in VERSIONS.glob("*.py") if p.name != "__init__.py")


def _is_stub_body(body: list[ast.stmt]) -> tuple[bool, str]:
    """Return (is_stub, reason). Treats as stub:
    - Single `pass` statement
    - Single `Ellipsis` (...)
    - Single `raise NotImplementedError(...)` (with optional message)
    - Empty body
    - Body containing ONLY a docstring (no executable code)
    """
    if not body:
        return True, "empty body"

    # Strip a leading docstring if present.
    if (
        isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        body = body[1:]

    if not body:
        return True, "docstring only — no executable code"
    if len(body) == 1:
        only = body[0]
        if isinstance(only, ast.Pass):
            return True, "`pass` stub"
        if (
            isinstance(only, ast.Expr)
            and isinstance(only.value, ast.Constant)
            and only.value.value is Ellipsis
        ):
            return True, "`...` stub"
        if isinstance(only, ast.Raise):
            exc = only.exc
            # Bare `raise NotImplementedError` or `raise NotImplementedError(...)`
            if (
                isinstance(exc, ast.Name)
                and exc.id == "NotImplementedError"
            ):
                return True, "`raise NotImplementedError` stub"
            if (
                isinstance(exc, ast.Call)
                and isinstance(exc.func, ast.Name)
                and exc.func.id == "NotImplementedError"
            ):
                return True, "`raise NotImplementedError(...)` stub"
    return False, ""


@pytest.mark.parametrize(
    "migration",
    _migration_files(),
    ids=lambda p: p.name,
)
def test_migration_downgrade_not_stub(migration: pathlib.Path) -> None:
    """Every non-baseline migration must have a non-stub downgrade()."""
    tree = ast.parse(migration.read_text(), filename=str(migration))
    downgrade_funcs = [
        n for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == "downgrade"
    ]
    assert downgrade_funcs, (
        f"{migration.name}: no `downgrade()` function defined. "
        f"Every Alembic migration must declare a downgrade (or explicitly "
        f"document why downgrade is forbidden, like 001_baseline.py)."
    )
    assert len(downgrade_funcs) == 1, (
        f"{migration.name}: multiple `downgrade()` definitions — ambiguous."
    )

    if migration.name == BASELINE_FILENAME:
        # Baseline is exempt — it deliberately raises RuntimeError.
        return

    is_stub, reason = _is_stub_body(downgrade_funcs[0].body)
    assert not is_stub, (
        f"{migration.name}: downgrade() is a stub ({reason}). Post-baseline "
        f"migrations must define a working downgrade so prod can be rolled "
        f"back if the migration is shipped incorrectly. See Round-2 audit "
        f"Lens-5 Scenario C."
    )
