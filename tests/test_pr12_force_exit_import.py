"""A3.T5-β.1 finding #8 — PR #12 `/forceexit` import-resolution gate.

PR #12 (A3.T1.5b — carve 17 mutating strategy endpoints) moved
``submit_command`` from manager.py into routers/strategies_2.py, but the
``force_exit`` handler at manager.py L1045 + L1103 still calls it by
bare name. Without a transient import, `/forceexit` raises NameError on
every invocation.

PR #13 (A3.T1.6 — carve trades router) was supposed to fix this by
migrating the call sites; until #13 lands, this import keeps `/forceexit`
functional.

This gate enforces an invariant pair:
  (a) IF manager.py contains a bare ``submit_command(`` call,
  (b) THEN manager.py must also have an import of ``submit_command``
      from routers/strategies_2.py.

If a future commit removes the import while leaving the call sites,
this test fires loudly. When the migration to ``enqueue_durable_command``
finally happens (PR #13 / #14 territory), this gate fires too — at
which point you can delete both the import AND this test in one go.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
MANAGER_PY = REPO_ROOT / "nui" / "manager" / "manager.py"


def _manager_text() -> str:
    return MANAGER_PY.read_text()


def _has_bare_submit_command_call(text: str) -> bool:
    """True if manager.py invokes ``submit_command(...)`` as a bare name
    (i.e. not via attribute access like ``module.submit_command(...)``)."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id == "submit_command":
                return True
    return False


def _has_submit_command_import(text: str) -> bool:
    """True if manager.py imports ``submit_command`` from
    routers.strategies_2 (either ``.routers.strategies_2`` relative form
    or bare ``routers.strategies_2`` fallback form)."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if not node.module:
            continue
        if "routers.strategies_2" not in node.module:
            continue
        if any(alias.name == "submit_command" for alias in node.names):
            return True
    return False


def test_submit_command_call_paired_with_import():
    """The core invariant: bare ``submit_command(`` calls in manager.py
    require a matching import. Either both present (PR #12 + this fix)
    or both absent (post-PR #13 migration). Anything else is a NameError
    waiting to happen at runtime."""
    text = _manager_text()
    has_call = _has_bare_submit_command_call(text)
    has_import = _has_submit_command_import(text)
    if has_call:
        assert has_import, (
            "manager.py invokes submit_command() but does not import it "
            "from routers.strategies_2 — /forceexit will NameError. "
            "Either restore the transient import (β.1 finding #8) or "
            "migrate the call sites to enqueue_durable_command and "
            "delete this gate."
        )


def test_import_uses_three_form_fallback():
    """If the import is present, it must use the standard
    try-relative/except-flat pattern — same as every other router import
    in manager.py — to handle the manager-as-package vs uvicorn-flat
    invocation topologies. A naked ``from .routers...`` (no fallback)
    would break the uvicorn top-level entrypoint at the bottom of the
    file."""
    text = _manager_text()
    if not _has_submit_command_import(text):
        pytest.skip("import absent; nothing to check")
    # Look for the try/except pattern around the import.
    pattern = re.compile(
        r"try:\s*\n\s*from\s+\.routers\.strategies_2\s+import\s+submit_command"
        r".*?\n\s*except\s+ImportError:\s*\n\s*from\s+routers\.strategies_2"
        r"\s+import\s+submit_command",
        re.DOTALL,
    )
    assert pattern.search(text), (
        "submit_command import does not use the canonical try-relative/"
        "except-flat fallback pattern that the other router imports use"
    )


def test_known_call_sites_present_on_pr12():
    """Defensive: documents the call sites this gate is protecting. If
    someone moves them or refactors force_exit, update this test
    alongside the import."""
    text = _manager_text()
    # Two bare-name call sites in the force_exit handler.
    bare_calls = re.findall(r"^\s*command_result\s*=\s*submit_command\(", text, re.MULTILINE)
    assert len(bare_calls) >= 1, (
        "expected at least 1 bare submit_command() call in manager.py — "
        "if force_exit was refactored, either remove the transient "
        "import (β.1 finding #8) or update this test's expected shape"
    )


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
