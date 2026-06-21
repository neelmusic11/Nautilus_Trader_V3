"""nt004: no NEW imports of the RETIRED v1 strategy mixins (BP-004, LD-B+3).

Background
----------

Phase B migrated the live fleet off the 4-mixin inheritance chain
(``OrderLifecycleMixin`` / ``PositionMetadataMixin`` / ``SLGateMixin`` /
``DailyPnLKillMixin``) onto composed services + the service-binding forwarder
mixins in ``strategies/shared/services/`` (BP-003). BP-004 then **retired** the
4 v1 mixin modules (plus the frozen v1 parity oracles, the shelved S2/S7
strategies, and the v1-behaviour tests) to ``Nautilus_Strategies/retired/`` and
``NT-V3/retired/`` -- off the live import path and off CI.

This lint freezes that boundary: **no NEW live-tree code may import the v1
mixins.** A new strategy/helper/test that reaches for
``strategies.shared.sl_gate_mixin`` (etc.) fails the gate, steering authors to
the composed services. Since the modules now live only under ``retired/`` such
an import would also fail at runtime; the lint turns that into a clear,
authoring-time message.

This is a stand-alone AST checker (ruff has no user-plugin API), mirroring
``nt001_no_silent_import_error.py``. Invoke directly::

    python tools/ruff_rules/nt004_no_v1_imports.py [PATH ...]

and it is wired into the CI gate ``tests/test_nt004_no_v1_imports.py``, which
runs it over BOTH the NT-V3 tree and the sibling Nautilus_Strategies tree.

Rule
----

Flag any ``import`` statement that pulls a name from one of the 4 retired
modules, in either import spelling::

    from strategies.shared.sl_gate_mixin import SLGateMixin        # flagged
    from shared.sl_gate_mixin import SLGateMixin                   # flagged
    import strategies.shared.sl_gate_mixin                         # flagged
    import shared.sl_gate_mixin as m                               # flagged

A site is exempt only if EITHER:

  1. The import line (or the line directly above it) carries a per-site marker
     ``# OK: nt004-v1-import:<reason>`` (the deliberate, auditable escape
     hatch); OR
  2. The file lives under a ``tests/`` directory (test fixtures may import the
     v1 surface for a parity/regression test), or IS one of the retired mixin
     modules themselves.

The whole ``retired/`` tree is excluded from the scan outright (it is the
retired reference, by definition not "new code"). Earlier drafts also exempted
any ``*_v1_frozen.py`` or any ``test_*.py`` *by filename anywhere* -- that was
too broad (a new offender could dodge by filename), and is removed: the frozen
oracles now live under ``retired/`` (excluded), and test exemption is scoped to
the ``tests/`` directory.

Note: ``strategies.shared.entry_metadata`` (the BP-004 home of
``BaseEntryMetadata``) and ``strategies.shared.services.*`` are NOT retired and
are never flagged.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

# The 4 deprecated v1 mixin module *leaf* names. Matched against the tail of a
# dotted import path so both ``strategies.shared.X`` and ``shared.X`` spellings
# (and any future package prefix) are caught.
V1_MIXIN_MODULES: tuple[str, ...] = (
    "sl_gate_mixin",
    "position_metadata_mixin",
    "order_lifecycle_mixin",
    "daily_pnl_kill_mixin",
)

# A dotted module path is a v1 mixin iff its final two segments are
# ``shared.<one-of-the-four>``. (Guards against a coincidental top-level module
# literally named ``sl_gate_mixin`` outside the shared package.)
def _is_v1_mixin_path(dotted: str) -> bool:
    parts = dotted.split(".")
    if len(parts) < 2:
        return False
    return parts[-2] == "shared" and parts[-1] in V1_MIXIN_MODULES


_PER_SITE_MARKER = "# OK: nt004-v1-import:"

_DEFAULT_EXCLUDE_DIRS: tuple[str, ...] = (
    ".git",
    "__pycache__",
    ".pytest_cache",
    "strategy_actor",
    "alembic/versions",
    "nautilus_core",
    "retired",            # the retired v1 reference tree — by definition not new code
    "data",
    "logs",
    ".venv",
    "venv",
    "site-packages",
    "node_modules",
)


def _path_allowlisted(rel: Path) -> bool:
    """Files that may legitimately import the v1 mixins.

    Deliberately NARROW (the ``retired/`` tree is already excluded by
    ``_DEFAULT_EXCLUDE_DIRS``): only test fixtures under a ``tests/`` directory
    and the retired mixin modules themselves. Filename-based exemptions
    (``*_v1_frozen.py`` / bare ``test_*.py`` anywhere) were removed — they let a
    new offender dodge the gate by naming. New live code uses the per-site
    ``# OK: nt004-v1-import:<reason>`` marker if it ever genuinely must import.
    """
    parts = rel.parts
    # The retired mixin modules themselves (defensive — normally under retired/).
    if rel.name in {f"{m}.py" for m in V1_MIXIN_MODULES}:
        return True
    # Test fixtures, scoped to a `tests/` directory (NOT bare `test_*` anywhere).
    if "tests" in parts:
        return True
    return False


def _site_allowlisted(lines: list[str], lineno: int) -> bool:
    """Per-site ``# OK: nt004-v1-import:<reason>`` on the import line or the
    line directly above it (covers multi-line ``from ( ... )`` import openers)."""
    idx = lineno - 1  # ast lineno is 1-based
    if 0 <= idx < len(lines) and _PER_SITE_MARKER in lines[idx]:
        return True
    if 0 <= idx - 1 < len(lines) and _PER_SITE_MARKER in lines[idx - 1]:
        return True
    return False


def _offending_imports(tree: ast.AST) -> list[tuple[int, str]]:
    """Return (lineno, dotted-module) for each v1-mixin import node."""
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            # ``from X import ...`` -- node.module is the dotted X (None for
            # relative ``from . import``; level>0 we ignore, can't be the
            # absolute shared path).
            if node.module and node.level == 0 and _is_v1_mixin_path(node.module):
                hits.append((node.lineno, node.module))
        elif isinstance(node, ast.Import):
            # ``import X`` / ``import X as y`` -- each alias.name is a dotted path.
            for alias in node.names:
                if _is_v1_mixin_path(alias.name):
                    hits.append((node.lineno, alias.name))
    return hits


def find_offenders(repo_root: Path, exclude_dirs: tuple[str, ...]) -> list[str]:
    """Walk *.py under repo_root; return unallowlisted v1-mixin import sites as
    ``relpath:line: module`` strings."""
    offenders: list[str] = []
    for path in sorted(repo_root.rglob("*.py")):
        rel = path.relative_to(repo_root)
        if any(part in exclude_dirs for part in rel.parts):
            continue
        # Also honor "a/b" style nested excludes (e.g. "alembic/versions").
        rel_posix = rel.as_posix()
        if any("/" in ex and ex in rel_posix for ex in exclude_dirs):
            continue
        if _path_allowlisted(rel):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        # Cheap pre-filter before paying for an AST parse.
        if not any(m in text for m in V1_MIXIN_MODULES):
            continue
        try:
            tree = ast.parse(text, filename=str(path))
        except SyntaxError:
            continue
        lines = text.splitlines()
        for lineno, dotted in _offending_imports(tree):
            if _site_allowlisted(lines, lineno):
                continue
            offenders.append(f"{rel}:{lineno}: imports {dotted}")
    return offenders


if __name__ == "__main__":
    args = sys.argv[1:] or ["."]
    any_offender = False
    for arg in args:
        root = Path(arg).resolve()
        offs = find_offenders(root, _DEFAULT_EXCLUDE_DIRS)
        if offs:
            any_offender = True
            print(f"\nnt004 offenders under {root}:", file=sys.stderr)
            for o in offs:
                print(f"  {o}", file=sys.stderr)
            print(
                f"\n  Total: {len(offs)} new v1-mixin import(s).\n"
                "  The v1 mixins (sl_gate_mixin / position_metadata_mixin /\n"
                "  order_lifecycle_mixin / daily_pnl_kill_mixin) are deprecated\n"
                "  (BP-004/NT004). New code must use strategies.shared.services.*\n"
                "  + the forwarder mixins instead. If this import is a grandfathered\n"
                "  not-yet-migrated/shelved strategy, tag the line with\n"
                "  `# OK: nt004-v1-import:<reason>`.\n",
                file=sys.stderr,
            )
    sys.exit(1 if any_offender else 0)
