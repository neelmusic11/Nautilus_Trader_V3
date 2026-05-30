"""Pytest baseline-health regression gates.

A separate session triaged the pytest baseline at the NT-V3 root and
found 25 collection errors + 9 of 13 failures came from two structural
problems:

  1. No root pytest config — pytest swept the whole repo from the
     rootdir, hitting permission-denied dirs (data/, logs/),
     pgbackrest spool / repo, and the vendored nautilus_core/ tree.
     Result: ~10 errors before any tests/ module even loaded.

  2. Two live-server smoke modules (test_manager_boot.py, test_sdk_smoke.py)
     produced 8 failures + 23 errors when the manager stack was not
     running, because they fire `requests` calls at module / fixture
     setup with no reachability gate.

This module gates the fixes so a future commit can't silently regress
them.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = REPO_ROOT / "pyproject.toml"
TEST_MANAGER_BOOT = REPO_ROOT / "tests" / "test_manager_boot.py"
TEST_SDK_SMOKE = REPO_ROOT / "tests" / "test_sdk_smoke.py"


def _read(p: Path) -> str:
    return p.read_text()


# ─────────────────────────────────────────────────────────────────────────────
# Root pyproject.toml exists and constrains pytest discovery to tests/
# ─────────────────────────────────────────────────────────────────────────────

def test_pyproject_exists():
    assert PYPROJECT.is_file(), (
        f"pyproject.toml missing at repo root ({PYPROJECT}). Without it, "
        "pytest discovery sweeps data/, logs/, nautilus_core/, etc. and "
        "produces ~10 collection errors before any tests/ module loads."
    )


def test_pyproject_pins_testpaths_to_tests():
    """The `testpaths = ["tests"]` declaration is what keeps `pytest` (no
    args) from collecting outside `tests/`. If it disappears, the
    baseline error-storm comes back."""
    text = _read(PYPROJECT)
    # Tolerate the standard TOML forms: `testpaths = ["tests"]` or
    # `testpaths = ['tests']`. Reject empty or wrong-target lists.
    m = re.search(r"^testpaths\s*=\s*\[(.*?)\]\s*$", text, re.MULTILINE)
    assert m, (
        "pyproject.toml does not declare `testpaths = ...` under "
        "[tool.pytest.ini_options]. Add it back so `pytest` (no args) "
        "stays inside tests/."
    )
    targets = re.findall(r"['\"]([^'\"]+)['\"]", m.group(1))
    assert "tests" in targets, (
        f"pyproject.toml has testpaths={targets} which does not include "
        "`tests`. Restore so pytest discovery covers the curated suite."
    )


def test_pyproject_declares_strict_markers():
    """`--strict-markers` is what protects against the silent-skip
    failure mode where a typo'd `@pytest.mark.live_servr` no-ops the
    gate it was supposed to apply."""
    text = _read(PYPROJECT)
    assert re.search(r"strict-markers", text), (
        "pyproject.toml missing `--strict-markers` in addopts. Marker "
        "typos will silently no-op instead of failing the suite."
    )


def test_pyproject_registers_live_server_marker():
    """If we later switch from module-level skip to a per-test marker,
    this anchors the marker name so the strict-markers gate doesn't
    blow up on it."""
    text = _read(PYPROJECT)
    assert re.search(r"['\"]live_server\b", text), (
        "pyproject.toml does not register the `live_server` marker. "
        "Add it under [tool.pytest.ini_options] markers so "
        "@pytest.mark.live_server doesn't trip --strict-markers."
    )


# ─────────────────────────────────────────────────────────────────────────────
# Live-server modules guard their import-time HTTP calls
# ─────────────────────────────────────────────────────────────────────────────

def test_test_manager_boot_has_module_level_reachability_skip():
    """test_manager_boot.py must guard with a module-level
    `pytest.skip(..., allow_module_level=True)` so the suite stays
    clean when the manager isn't running."""
    text = _read(TEST_MANAGER_BOOT)
    assert re.search(
        r"pytest\.skip\([^)]*allow_module_level\s*=\s*True", text, re.DOTALL
    ), (
        "test_manager_boot.py is missing a module-level "
        "pytest.skip(allow_module_level=True) wrapping a manager-not-"
        "reachable check. Without it the suite reports 8 failures + 11 "
        "errors on every dev box that doesn't have the stack running."
    )


def test_test_manager_boot_calls_ping_in_reachability_probe():
    """The reachability gate should hit `/api/v1/ping` with a short
    timeout — otherwise it either picks the wrong URL or hangs."""
    text = _read(TEST_MANAGER_BOOT)
    assert "/api/v1/ping" in text, (
        "test_manager_boot.py module-level reachability probe must hit "
        "/api/v1/ping. Other endpoints either require auth or live on "
        "different prefixes."
    )


def test_test_sdk_smoke_is_module_level_skipped():
    """test_sdk_smoke.py targets an obsolete operator-SDK API
    (`NTClient`). Until rewritten against `NautilusUIClient`, the whole
    module is skipped at import time."""
    text = _read(TEST_SDK_SMOKE)
    # Must have an unconditional module-level skip near the top.
    tree = ast.parse(text)
    top_level = [
        node for node in tree.body
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
    ]
    skip_calls = [
        node for node in top_level
        if isinstance(node.value.func, ast.Attribute)
        and node.value.func.attr == "skip"
        and any(
            isinstance(k, ast.keyword)
            and k.arg == "allow_module_level"
            and isinstance(k.value, ast.Constant)
            and k.value.value is True
            for k in node.value.keywords
        )
    ]
    assert skip_calls, (
        "test_sdk_smoke.py is missing an unconditional module-level "
        "pytest.skip(allow_module_level=True). The module references "
        "the obsolete `NTClient` symbol that doesn't exist anymore — "
        "without the skip, every test raises ImportError at fixture "
        "setup."
    )
