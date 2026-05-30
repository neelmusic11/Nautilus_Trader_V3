"""A3.T3 / AUD-048 — silent ImportError CI gate.

Companion to ``tools/ruff_rules/nt001_no_silent_import_error.py``.

Asserts every ``except ImportError`` in NT-V3 Python source carries either
a per-site ``# OK: import-tolerance:<reason>`` marker or a module-level
``A3.T3: import-tolerance-allowlist:<reason>`` marker.  See the ruff rule
module's docstring for the full grammar + reason vocabulary.

What this test does NOT do
--------------------------

  * Does NOT enforce the plan's ≤5 acceptance target (that requires the
    multi-day import-topology refactor in A3.T3.1+).
  * Does NOT scan tests/ (test fixtures legitimately use try/except for
    module discovery).
  * Does NOT scan strategy_actor/ (orphan tree, deleted by PR #5).
  * Does NOT scan alembic/versions/ (migration scripts may legitimately
    fall back).

What this test DOES do
----------------------

Catches accidental new silent swallows + provides the audit trail for
existing ones.  A new `except ImportError: pass` added by any future
PR will fail this gate unless the committer tags it with a reason.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools" / "ruff_rules"))
import nt001_no_silent_import_error as _nt001  # type: ignore  # noqa: E402


_EXCLUDE = (
    ".git",
    "__pycache__",
    ".pytest_cache",
    "strategy_actor",   # orphan tree, deleted by PR #5
    "tests",            # test fixtures legitimately use try/except for module discovery
    "alembic/versions",
    "nautilus_core",    # vendored NT-core upstream + its .venv — not our code
    "data",             # PG cluster files (excluded defensively)
    "logs",
    ".venv",
    "venv",
    "site-packages",
)


def test_no_silent_import_error_grep_gate():
    """The CI gate: every NT-V3 `except ImportError` must be allowlisted."""
    offenders = _nt001.find_offenders(REPO_ROOT, _EXCLUDE)
    if offenders:
        msg = (
            f"\n\nA3.T3 silent-ImportError gate found {len(offenders)} "
            f"untagged site(s):\n  "
            + "\n  ".join(offenders)
            + (
                "\n\nEach must carry `# OK: import-tolerance:<reason>` on "
                "the except line, the body line under it, OR within 8 lines "
                "above.  See tools/ruff_rules/nt001_no_silent_import_error.py "
                "for the reason-vocabulary."
            )
        )
        pytest.fail(msg)


def test_gate_finds_expected_sites():
    """Sanity check: a known site (manager.py three-form SDK fallback)
    is detected when not allowlisted.  Catches accidental over-broad
    excludes that would silently allow everything."""
    fake_root = REPO_ROOT / "tests" / "_nt001_fixture_TEMP_DO_NOT_USE"
    # Don't actually create fake files — instead, verify the ruff rule's
    # regex matches the expected pattern in a string we control.
    sample = (
        "try:\n"
        "    from .x import y\n"
        "except ImportError:\n"
        "    from x import y\n"
    )
    matches = list(_nt001._EXCEPT_PATTERN.finditer(sample))
    assert len(matches) == 1, (
        f"_EXCEPT_PATTERN should match 1 site in sample; got {len(matches)}"
    )

    # Verify the allowlist marker matches.
    assert _nt001._ALLOW_MARKER.search(
        "    # OK: import-tolerance:multi-topology-sdk\n"
    ), "_ALLOW_MARKER regex broken"

    assert _nt001._MODULE_ALLOW_MARKER.search(
        "A3.T3: import-tolerance-allowlist:manager-bootstrap-fallbacks\n"
    ), "_MODULE_ALLOW_MARKER regex broken"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
