"""A3.T3 / AUD-048 — silent ImportError CI gate.

Companion to ``tools/ruff_rules/nt001_no_silent_import_error.py``.

Asserts every ``except ImportError`` (and post-β.1, every
``except ModuleNotFoundError``, including multi-line tuple forms) in
NT-V3 Python source carries either a per-site
``# OK: import-tolerance:<reason>`` marker or a module-level
``A3.T3: import-tolerance-allowlist:<reason>`` marker.  See the ruff
rule module's docstring for the full grammar + reason vocabulary.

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
existing ones.  A new ``except ImportError: pass`` (or
``except ModuleNotFoundError`` / multi-line tuple form) added by any
future PR will fail this gate unless the committer tags it with a
reason.
"""
from __future__ import annotations

import sys
import textwrap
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


# ─────────────────────────────────────────────────────────────────────────────
# AST detection coverage (A3.T5-β.1 finding #18)
# ─────────────────────────────────────────────────────────────────────────────
#
# Each test below writes a single-file fixture to a tmp dir and runs
# find_offenders against it. The fixture covers exactly one detection
# shape the pre-β.1 regex implementation missed.


def _write_fixture(tmp_path: Path, src: str) -> Path:
    """Write a single .py fixture under tmp_path/lib/ and return tmp_path
    (the root the gate scans). The 'lib' subdir keeps the fixture out
    of the gate's default excludes (tests/, __pycache__/, etc.)."""
    lib = tmp_path / "lib"
    lib.mkdir(exist_ok=True)
    (lib / "fixture.py").write_text(textwrap.dedent(src))
    return tmp_path


def test_ast_catches_single_line_import_error(tmp_path):
    """Baseline: the pre-β.1 regex caught this; AST must too."""
    root = _write_fixture(
        tmp_path,
        """
        try:
            from .x import y
        except ImportError:
            from x import y
        """,
    )
    offenders = _nt001.find_offenders(root, ())
    assert len(offenders) == 1, f"expected 1 offender, got {offenders}"
    assert "fixture.py" in offenders[0]


def test_ast_catches_module_not_found_error(tmp_path):
    """β.1 finding #18 — closes hole #2: bare ModuleNotFoundError, an
    ImportError subclass that has the same incident-masking behavior,
    was invisible to the regex form."""
    root = _write_fixture(
        tmp_path,
        """
        try:
            import psutil
        except ModuleNotFoundError:
            psutil = None
        """,
    )
    offenders = _nt001.find_offenders(root, ())
    assert len(offenders) == 1, f"expected 1 offender, got {offenders}"
    assert "ModuleNotFoundError" in offenders[0] or "fixture.py" in offenders[0]


def test_ast_catches_multiline_tuple_except(tmp_path):
    """β.1 finding #18 — closes hole #1: multi-line tuple forms
    (`except (\\n  ImportError,\\n) as e:`) — the regex's `[^)]*`
    didn't span newlines."""
    root = _write_fixture(
        tmp_path,
        """
        try:
            from .x import y
        except (
            ImportError,
            ValueError,
        ) as e:
            pass
        """,
    )
    offenders = _nt001.find_offenders(root, ())
    assert len(offenders) == 1, f"expected 1 offender, got {offenders}"


def test_ast_does_not_catch_unrelated_exception(tmp_path):
    """Negative: ``except KeyError:`` must NOT be flagged. The detector
    only cares about ImportError + ModuleNotFoundError; everything else
    is out of scope (other linters cover bare-except, etc.)."""
    root = _write_fixture(
        tmp_path,
        """
        try:
            d = {"a": 1}["b"]
        except KeyError:
            d = None
        """,
    )
    offenders = _nt001.find_offenders(root, ())
    assert offenders == [], f"expected no offenders, got {offenders}"


def test_ast_does_not_catch_bare_except(tmp_path):
    """Negative: bare ``except:`` (no exception class) is broader than
    this rule's scope. Other linters (E722, etc.) catch it."""
    root = _write_fixture(
        tmp_path,
        """
        try:
            x = 1
        except:
            pass
        """,
    )
    offenders = _nt001.find_offenders(root, ())
    assert offenders == [], f"expected no offenders, got {offenders}"


def test_ast_respects_inline_allowlist_marker(tmp_path):
    """Marker on the except line itself — the simplest allowlist form."""
    root = _write_fixture(
        tmp_path,
        """
        try:
            from .x import y
        except ImportError:  # OK: import-tolerance:multi-topology-sdk
            from x import y
        """,
    )
    offenders = _nt001.find_offenders(root, ())
    assert offenders == [], f"marker should suppress, got {offenders}"


def test_ast_respects_body_line_allowlist_marker(tmp_path):
    """Marker on the body line directly below the except (common
    pattern: ``except ImportError:\\n    pass  # OK: ...``)."""
    root = _write_fixture(
        tmp_path,
        """
        try:
            from .x import y
        except ImportError:
            pass  # OK: import-tolerance:test-only
        """,
    )
    offenders = _nt001.find_offenders(root, ())
    assert offenders == [], f"body-line marker should suppress, got {offenders}"


def test_ast_respects_module_level_allowlist_marker(tmp_path):
    """Module-level allowlist via docstring marker — for files with
    ~15 multi-topology fallbacks (e.g. manager.py)."""
    root = _write_fixture(
        tmp_path,
        '''
        """Test module.

        A3.T3: import-tolerance-allowlist:manager-bootstrap-fallbacks
        """
        try:
            from .x import y
        except ImportError:
            from x import y

        try:
            from .z import w
        except ModuleNotFoundError:
            w = None
        ''',
    )
    offenders = _nt001.find_offenders(root, ())
    assert offenders == [], f"module marker should suppress all, got {offenders}"


def test_ast_marker_regexes_still_compile():
    """Defensive: the two marker regexes are still loadable + match
    their canonical strings. If anyone refactors the regex form,
    the assertions below catch silent breakage."""
    assert _nt001._ALLOW_MARKER.search(
        "    # OK: import-tolerance:multi-topology-sdk\n"
    ), "_ALLOW_MARKER regex broken"
    assert _nt001._MODULE_ALLOW_MARKER.search(
        "A3.T3: import-tolerance-allowlist:manager-bootstrap-fallbacks\n"
    ), "_MODULE_ALLOW_MARKER regex broken"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
