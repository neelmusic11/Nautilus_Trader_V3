"""nt001: no silent except ImportError (A3.T3, AUD-048, LD-6).

NT-V3 historically used ``try/except ImportError: pass`` (or a swallowed
fallback chain) at 76+ sites to handle multi-topology SDK imports
(strategy_actor bind-mount, manager package, ops-container container).
Silent swallows hide real ImportErrors — e.g. a misnamed module path or
missing dependency installed in some containers but not others — and
showed up in the 2026-05-26 P0 incident (ns4dca-ctl SDK silently
unavailable for 35 h).

This module is a stand-alone lint helper invoked by:

  python tools/ruff_rules/nt001_no_silent_import_error.py [PATH ...]

It is also wired into the CI grep gate at
``tests/test_no_silent_import_error.py`` (companion to A3.T2's
``test_single_writer_live_trades.py``).

Rule
----

Every ``except ImportError`` (or ``except (ImportError, …)`` tuple,
or ``except ModuleNotFoundError`` — the ImportError subclass that has
the same swallow surface) must either:

  1. Have a per-site marker ``# OK: import-tolerance:<reason>`` on the
     except line itself OR within 8 lines above OR on the body line
     directly under the except, OR
  2. Be in a file whose first 60 lines contain a module-level marker
     ``A3.T3: import-tolerance-allowlist:<reason>`` (allowlists every
     site in the module under one shared reason — for files like
     ``manager.py`` that have ~15 multi-topology fallbacks).

Detection (A3.T5-β.1 finding #18: AST-based)
--------------------------------------------

Pre-β.1 the rule used a single-line regex
(``^\\s*except\\s*\\(?[^)]*\\bImportError\\b[^)]*\\)?\\s*[:,]``). Three
holes:

  * Multi-line tuple clauses like ``except (\\n  ImportError,\\n)
    as e:`` never matched (regex's ``[^)]*`` doesn't span newlines).
  * Bare ``except ModuleNotFoundError:`` (an ImportError subclass)
    was not caught even though it has the same incident-masking
    behavior.
  * Tuples whose first element is one of the catches but with extra
    whitespace fell through edge cases.

β.1 switched to ``ast.parse`` + a NodeVisitor that walks every
``Try.handlers`` element. The handler's ``type`` (``ast.Name``,
``ast.Tuple``, or ``None`` for bare ``except:``) is inspected
directly, so all three holes close.

Suggested reason vocabulary
---------------------------

  * ``multi-topology-sdk``      — three-form fallback (``.X`` → ``nui.sdk.X``
                                  → ``X``) for the three SDK install
                                  layouts (strategy bind-mount, manager
                                  package, ops-container)
  * ``optional-dep``            — graceful degrade when an optional
                                  package (psutil, redis, etc.) isn't
                                  installed in this container
  * ``router-bootstrap``        — ``.routers.X`` vs ``routers.X`` for
                                  manager package vs. uvicorn entry-point
                                  imports
  * ``test-only``               — fallback only for the testing environment
                                  where the production dep isn't available
  * ``legacy-shim``             — pending removal; documented migration target

Migration roadmap (A3.T3.1+)
----------------------------

Per ``COMPLEXITY_REDESIGN_PLAN_A_B_BPLUS_2026_05_20.md §4.4.3`` acceptance:
``grep -c "except ImportError" ≤ 5 documented sites``.  Reaching that
target requires extracting a central ``safe_import("nui.manager.X",
"X")`` helper and migrating ~60 call sites to use it.  That refactor
is multi-day work and is **deferred** out of A3.T3.0 (this commit) into
A3.T3.1+ as a follow-on.

For A3.T3.0, the goal is observability + intent: every silent swallow
is explicitly tagged with a reason so future incidents have evidence to
follow + code reviewers can spot a newly-added untagged silence.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path


# Per-site marker (Python comment).
_ALLOW_MARKER = re.compile(
    r"#\s*OK:\s*import-tolerance:[a-z0-9_\-]+",
    re.IGNORECASE,
)

# Module-level marker (works inside docstrings; no `#` prefix required).
_MODULE_ALLOW_MARKER = re.compile(
    r"A3\.T3:\s*import-tolerance-allowlist:[a-z0-9_\-]+",
    re.IGNORECASE,
)

_MODULE_MARKER_LOOKAHEAD = 60
_LOOKBACK_LINES = 8
_LOOKAHEAD_LINES = 1  # tag may appear on the body line right under the except

# Exception names this rule cares about. ImportError + its subclass
# ModuleNotFoundError; a tuple that includes either, mixed with anything
# else (e.g. ``except (ImportError, KeyError):``), still counts.
_TARGET_EXCEPTIONS = frozenset({"ImportError", "ModuleNotFoundError"})


def _module_allowlisted(lines: list[str]) -> bool:
    for line in lines[:_MODULE_MARKER_LOOKAHEAD]:
        if _MODULE_ALLOW_MARKER.search(line):
            return True
    return False


def _site_allowlisted(lines: list[str], idx: int) -> bool:
    """idx is 0-based line index of the except clause's header line."""
    # Check inline tag on the except line.
    if _ALLOW_MARKER.search(lines[idx]):
        return True
    # Check the immediately-following body line (common pattern: tag the
    # `pass` line directly under the except).
    if idx + _LOOKAHEAD_LINES < len(lines):
        if _ALLOW_MARKER.search(lines[idx + _LOOKAHEAD_LINES]):
            return True
    # Check lines above.
    start = max(0, idx - _LOOKBACK_LINES)
    for i in range(start, idx):
        if _ALLOW_MARKER.search(lines[i]):
            return True
    return False


def _handler_matches_target(handler: ast.ExceptHandler) -> bool:
    """True if this handler catches ImportError, ModuleNotFoundError, or
    a tuple containing either."""
    if handler.type is None:
        # Bare ``except:`` — broadest possible swallow; out of scope for
        # this rule (it has its own bare-except linter elsewhere).
        return False
    return _expr_mentions_target(handler.type)


def _expr_mentions_target(node: ast.expr) -> bool:
    """Walk the exception-type expression; return True if any leaf
    ``ast.Name`` matches one of the target exception names. Handles
    bare names, tuples (``except (A, B):``), and unlikely-but-legal
    forms like ``Foo.ImportError`` (treated as not-a-target — only
    bare-name matches the canonical use)."""
    if isinstance(node, ast.Name):
        return node.id in _TARGET_EXCEPTIONS
    if isinstance(node, ast.Tuple):
        return any(_expr_mentions_target(elt) for elt in node.elts)
    return False


def _find_handlers_for_target(tree: ast.AST) -> list[ast.ExceptHandler]:
    """Walk the AST and return every except-handler that catches at
    least one target exception."""
    matched: list[ast.ExceptHandler] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            for handler in node.handlers:
                if _handler_matches_target(handler):
                    matched.append(handler)
    return matched


def find_offenders(repo_root: Path, exclude_dirs: tuple[str, ...]) -> list[str]:
    """Walk *.py files under repo_root; return untagged except-ImportError /
    except-ModuleNotFoundError sites as ``path:line: snippet`` strings."""
    offenders: list[str] = []
    for path in repo_root.rglob("*.py"):
        rel = path.relative_to(repo_root)
        parts = rel.parts
        if any(part in exclude_dirs for part in parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        # Cheap pre-filter: if neither exception name appears, no need
        # to parse the whole file.
        if not any(exc in text for exc in _TARGET_EXCEPTIONS):
            continue
        try:
            tree = ast.parse(text, filename=str(rel))
        except SyntaxError:
            # If the file doesn't parse, it can't run — leave it for
            # the syntax-checker to surface. Skip here.
            continue
        lines = text.splitlines()
        if _module_allowlisted(lines):
            continue
        for handler in _find_handlers_for_target(tree):
            # handler.lineno is 1-based; convert to 0-based index for
            # the lookback / lookahead window.
            idx = handler.lineno - 1
            if _site_allowlisted(lines, idx):
                continue
            snippet = (
                lines[idx].strip() if 0 <= idx < len(lines) else "<unavailable>"
            )
            offenders.append(f"{rel}:{handler.lineno}: {snippet}")
    return offenders


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        args = ["."]
    exclude = (
        ".git",
        "__pycache__",
        ".pytest_cache",
        "strategy_actor",   # orphan tree, deleted by PR #5
        "tests",            # test fixtures often use try/except for module discovery
        "alembic/versions",
        "nautilus_core",    # vendored NT-core upstream
        "data",
        "logs",
        ".venv",
        "venv",
        "site-packages",
    )
    any_offender = False
    for arg in args:
        root = Path(arg).resolve()
        offs = find_offenders(root, exclude)
        if offs:
            any_offender = True
            print(f"\nnt001 offenders under {root}:", file=sys.stderr)
            for o in offs:
                print(f"  {o}", file=sys.stderr)
            print(
                f"\n  Total: {len(offs)} untagged "
                f"`except ImportError` / `except ModuleNotFoundError` site(s).\n"
                f"  Tag each with `# OK: import-tolerance:<reason>` on the\n"
                f"  except line, the body line under it, OR within "
                f"{_LOOKBACK_LINES} lines above.\n"
                f"  For whole-module exemptions, add\n"
                f"  `A3.T3: import-tolerance-allowlist:<reason>` in the\n"
                f"  first {_MODULE_MARKER_LOOKAHEAD} lines.\n",
                file=sys.stderr,
            )
    sys.exit(1 if any_offender else 0)
