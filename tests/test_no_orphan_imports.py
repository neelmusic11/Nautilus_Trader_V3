"""A2.T1 acceptance gate — no Python module may import from the deleted
`strategy_actor` tree.

The orphan tree at `/home/neelesh/NT-V3/strategy_actor/` was deleted
2026-05-24 (A2.T1.1 → A2.T1.3) after the 2026-05-23 drift audit
confirmed it was a silent fork of `Nautilus_Strategies/strategies/
shared/` with one critical content gap (futures_risk Content-Type
header) already propagated to NS in commit 53c4428.

This test enforces that no new code accidentally resurrects the
orphan import path. Future maintainers reaching for `from
strategy_actor.shared.X import Y` should be redirected to `from
strategies.shared.X import Y` instead (the NS canonical path).

Scope: any Python import statement under /home/neelesh/NT-V3 except
this test file. Docstring/comment mentions of `strategy_actor` are
allowed (and intentional in places like `manager.py:96` that
document the removal).
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


# Match real import statements, not bare-string mentions in comments / docs.
# `^\s*(from strategy_actor|import strategy_actor)` excludes comment-only
# lines because the leading-whitespace-then-keyword pattern doesn't match a
# `#`-prefixed line.
IMPORT_PATTERN = re.compile(r"^\s*(?:from|import)\s+strategy_actor\b")


def _python_files_under(root: Path) -> list[Path]:
    """Enumerate .py files we should scan. Skip venvs, vendored trees, and
    this test file itself."""
    skip_dirs = {
        "__pycache__",
        ".venv",
        "nautilus_core",
        "node_modules",
        ".git",
    }
    out: list[Path] = []
    for path in root.rglob("*.py"):
        if path.resolve() == Path(__file__).resolve():
            continue
        parts = set(path.parts)
        if parts & skip_dirs:
            continue
        out.append(path)
    return out


def test_no_strategy_actor_imports_anywhere():
    """No Python module under NT-V3 may import from `strategy_actor`."""
    offenders: list[tuple[Path, int, str]] = []
    for py in _python_files_under(REPO_ROOT):
        try:
            text = py.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            if IMPORT_PATTERN.search(line):
                offenders.append((py.relative_to(REPO_ROOT), lineno, line.strip()))

    if offenders:
        msg = ["Found strategy_actor imports (expected 0 after A2.T1):"]
        for path, lineno, line in offenders:
            msg.append(f"  {path}:{lineno}: {line}")
        msg.append("")
        msg.append(
            "The strategy_actor/ tree was deleted in commit 92e28b0 + 7856f90"
            " + the A2.T1.3 final commit. Use `from strategies.shared.X import"
            " Y` instead (canonical NS path; requires Nautilus_Strategies on"
            " sys.path, which the runner containers already wire via bind"
            " mount + PYTHONPATH=/app)."
        )
        raise AssertionError("\n".join(msg))


def test_strategy_actor_directory_does_not_exist():
    """The orphan tree directory itself must be gone."""
    orphan = REPO_ROOT / "strategy_actor"
    assert not orphan.exists(), (
        f"Orphan tree resurrected at {orphan}. A2.T1 deleted it 2026-05-24; "
        f"do not re-create. Use Nautilus_Strategies/strategies/shared/ instead."
    )


def test_grep_acceptance_assertion_passes():
    """The original A2.T1 plan's acceptance assertion runs clean.

    Mirrors `COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md:313`:
        grep -rn "from strategy_actor" /home/neelesh/NT-V3 --include="*.py" = 0
    """
    # Exclude `data/` and `logs/` (postgres-owned dirs that this user can't
    # read) so the grep can return rc=1 (no matches) instead of rc=2 (errors).
    result = subprocess.run(
        [
            "grep",
            "-rn",
            "--include=*.py",
            "--exclude-dir=__pycache__",
            "--exclude-dir=.venv",
            "--exclude-dir=nautilus_core",
            "--exclude-dir=data",
            "--exclude-dir=logs",
            "--exclude=test_no_orphan_imports.py",
            "from strategy_actor",
            str(REPO_ROOT),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1, (
        "Expected `grep ... 'from strategy_actor'` to return 1 (no hits). "
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
